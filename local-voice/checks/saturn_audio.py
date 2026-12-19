import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
from haru_mlx.frames import Frame

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import saturn
import worker


class GermanTests(unittest.TestCase):
    def test_hashes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"config"
            p.write_bytes(b"hello")
            self.assertTrue(saturn.valid(p, "b6fc4c620b67d95f953a5c1c1230aaab5db5a1b0"))
            self.assertTrue(saturn.valid(p, hashlib.sha256(b"hello").hexdigest()))
            self.assertFalse(saturn.valid(p, "0"*64))

    def test_prompt(self):
        self.assertIn("auf Deutsch", worker.german_prompt())

    def test_duplex(self):
        observed = []
        sample = np.full((3200, 1), 0.25, dtype=np.float32)
        speaker = np.zeros_like(sample)
        def frame(i):
            return Frame(np.full(3200, 0.125, dtype=np.float32), 0, "", i, 0.01, i == 2)
        class Stream:
            active = True
            def __init__(self, **args):
                self.args = args
                observed.append((args["samplerate"], args["blocksize"]))
            def __enter__(self):
                for _ in range(2):
                    self.args["callback"](sample, speaker, 3200, None, None)
                    observed.append(float(speaker[0,0]))
                return self
            def __exit__(self, *args):
                observed.append("closed")
        def step(pcm):
            self.assertEqual(pcm.shape, (3200,))
            self.assertTrue(np.all(pcm == 0.25))
            return frame(2)
        session = SimpleNamespace(start=lambda:frame(0), step=step)
        with patch("worker.emit"):
            worker.saturn_loop(session, SimpleNamespace(muted=False, read=lambda *args:""), Stream)
        self.assertEqual(observed, [(24000,3200),0.125,0.0,"closed"])

    def test_stop_before_microphone(self):
        session = SimpleNamespace(start=lambda:SimpleNamespace(done=False))
        worker.saturn_loop(session, SimpleNamespace(read=lambda:"stop"), None)


if __name__ == "__main__":
    unittest.main()
