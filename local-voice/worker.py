"""One supervised process per call. stdin carries controls, stdout only events."""
import fcntl
import json
import os
import select
import sys
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FRAME = 1920
RATE = 24000
CODEC = "tokenizer-e351c8d8-checkpoint125.safetensors"


def emit(kind, value):
    print(json.dumps({"type": kind, "value": value}), flush=True)


class Control:
    def __init__(self):
        self.muted = False
        self.partial = b""

    def read(self, timeout=0):
        if not select.select([0], [], [], timeout)[0]:
            return ""
        data = os.read(0, 1024)
        if not data:
            return "stop"
        *commands, self.partial = (self.partial + data).split(b"\n")
        for cmd in commands:
            if cmd in (b"stop", b"finish"):
                return cmd.decode()
            if cmd in (b"mute", b"resume"):
                self.muted = cmd == b"mute"
                emit("mute", self.muted)
        return ""


def draft(root, control):
    import sounddevice as sd
    import vosk

    vosk.SetLogLevel(-1)
    model = vosk.Model(str(root / "vosk-model-small-de-0.15"))
    decoder = vosk.KaldiRecognizer(model, 16000)
    if control.read():
        return
    phrases = []
    with sd.RawInputStream(samplerate=16000, channels=1, dtype="int16") as mic:
        emit("status", "Diktat DE")
        end = time.monotonic() + 60
        while time.monotonic() < end:
            action = control.read()
            if action == "stop":
                return
            if action == "finish":
                break
            block, _ = mic.read(1600)
            if decoder.AcceptWaveform(bytes(block)):
                phrase = json.loads(decoder.Result())["text"].strip()
                if phrase == "diktat abbrechen":
                    return
                if phrase == "diktat beenden":
                    break
                phrases.append(phrase)
    phrases.append(json.loads(decoder.FinalResult())["text"])
    emit("draft", " ".join(phrases).strip())


class Audio:
    def __init__(self, control):
        self.control = control
        self.incoming = deque(maxlen=4)
        self.outgoing = deque(maxlen=4)

    def transfer(self, mic, speaker, frames, timing, flags):
        # Keep callbacks bounded. Never queue more than 320 ms of stale audio.
        samples = mic[:, 0].copy()
        if self.control.muted:
            samples.fill(0)
        self.incoming.append(samples)
        if self.outgoing:
            speaker[:, 0] = self.outgoing.popleft()
        else:
            speaker.fill(0)


def talk(root, name, control):
    import numpy as np
    import sounddevice as sd
    import rustymimi
    import mlx.core as mx
    import mlx.nn as nn
    from moshi_mlx import models, utils

    weights = root / name
    model = models.Lm(models.config_v0_1())
    model.set_dtype(mx.bfloat16)
    nn.quantize(model, bits=4, group_size=32)
    model.load_weights(str(weights / "model.q4.safetensors"), strict=True)
    model.warmup()
    gen = models.LmGen(model=model, max_steps=4000, text_sampler=utils.Sampler(),
                       audio_sampler=utils.Sampler(), check=False)
    codec = rustymimi.StreamTokenizer(str(weights / CODEC))
    audio = Audio(control)
    if control.read():
        return
    with sd.Stream(samplerate=RATE, blocksize=FRAME, channels=1,
                   dtype="float32", callback=audio.transfer) as stream:
        emit("status", "Omni live")
        deadline = time.monotonic() + 300
        pending = False
        while time.monotonic() < deadline:
            was_muted = control.muted
            if control.read(0.001):
                return
            if not stream.active:
                raise RuntimeError("Audioverbindung unterbrochen.")
            if was_muted != control.muted:
                audio.incoming.clear()
            if not pending and audio.incoming:
                codec.encode(audio.incoming.popleft())
                pending = True
            tokens = codec.get_encoded()
            if tokens is not None:
                pending = False
                gen.step(mx.array(tokens).transpose(1, 0)[:, :8])[0].item()
                reply = gen.last_audio_tokens()
                if reply is not None:
                    codec.decode(np.array(reply).astype(np.uint32))
            decoded = codec.get_decoded()
            if decoded is not None:
                audio.outgoing.append(decoded)


def main(mode):
    os.environ["HF_HUB_OFFLINE"] = "1"
    with (ROOT / "call.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Omni ist schon in einem anderen Fenster aktiv.") from None
        control = Control()
        if mode == "draft":
            draft(ROOT, control)
        elif mode in ("moshiko", "moshika"):
            talk(ROOT, mode, control)
        else:
            raise ValueError("Unbekanntes Modell")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as exc:
        emit("error", str(exc))
        sys.exit(1)
