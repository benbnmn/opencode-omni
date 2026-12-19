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
        # Keep callbacks bounded. Never queue more than four frames of stale audio.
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


def german_prompt():
    from haru_mlx.prompt import card_templates, render_card
    return render_card({
        "name": "Omni", "backchannel": "mid",
        "persona": "Du bist ein hilfreicher Gesprächspartner. Antworte kurz und natürlich auf Deutsch.",
        "relationship": "Ihr duzt euch.",
        "situation": "Ihr sprecht miteinander. Du hast keinen Zugriff auf Dateien oder Bildschirm.",
    }, card_templates()["templates"]["de"])


def saturn_session(root):
    from haru_mlx import DuplexConfig, DuplexSession, HaruModel
    directory = root / "saturn"
    if not (directory / "model.safetensors").is_file():
        raise FileNotFoundError("Saturn DE fehlt. Bitte die Installation abschließen.")
    model = HaruModel.from_pretrained(str(directory), quantize=8)
    return DuplexSession(model, system_prompt=german_prompt(),
                         config=DuplexConfig(temperature=0.5, top_k=25))


def saturn_loop(session, control, stream_factory):
    audio = Audio(control)
    # 3200 mono samples at 24 kHz = one duplex step, independent of Moshi's Mimi codec.
    frame = session.start()
    if frame.done or control.read():
        return
    audio.outgoing.append(frame.audio)
    with stream_factory(samplerate=RATE, blocksize=3200, channels=1,
                        dtype="float32", callback=audio.transfer) as stream:
        emit("status", "Saturn DE · live")
        deadline = time.monotonic() + 300
        while not frame.done and time.monotonic() < deadline:
            before = control.muted
            if control.read(0.005):
                return
            if before != control.muted:
                audio.incoming.clear()
            if not stream.active:
                raise RuntimeError("Audioverbindung unterbrochen.")
            if audio.incoming:
                frame = session.step(audio.incoming.popleft())
                audio.outgoing.append(frame.audio)


def main(mode):
    os.environ["HF_HUB_OFFLINE"] = "1"
    if mode == "saturn" and Path(sys.prefix) != ROOT / "saturn-env":
        # Haru and Moshi require different MLX releases. Replace the worker, no extra child.
        py = ROOT/"saturn-env/bin/python"
        os.execv(py, [str(py), "-I", "-u", str(ROOT/"worker.py"), "saturn-local"])
    with (ROOT / "call.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Omni ist schon in einem anderen Fenster aktiv.") from None
        control = Control()
        if mode == "saturn-local":
            import sounddevice as sd
            emit("status", "Saturn DE lädt …")
            saturn_loop(saturn_session(ROOT), control, sd.Stream)
        elif mode == "saturn-check":
            import numpy as np
            session = saturn_session(Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT)
            session.start()
            for _ in range(3):
                frame = session.step(np.zeros(3200, dtype=np.float32))
                if frame.audio.shape != (3200,) or not np.isfinite(frame.audio).all():
                    raise RuntimeError("Ungültiges Audioformat von Saturn.")
            emit("status", "Saturn DE bereit")
        elif mode == "draft":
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
