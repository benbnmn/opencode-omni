import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

import numpy as np
import rustymimi

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import worker


class AudioTests(unittest.TestCase):
    def test_pause(self):
        ctrl = worker.Control()
        audio = worker.Audio(ctrl)
        mic = np.ones((1920, 1), dtype=np.float32)
        speaker = mic.copy()
        audio.transfer(mic, speaker, 1920, None, None)
        self.assertFalse(speaker.any())
        self.assertTrue(audio.incoming.pop().all())
        ctrl.muted = True
        audio.outgoing.append(mic[:, 0])
        audio.transfer(mic, speaker, 1920, None, None)
        self.assertTrue(speaker.all())
        self.assertFalse(audio.incoming.pop().any())

    def test_latency_bound(self):
        audio = worker.Audio(worker.Control())
        data = np.zeros((1920, 1))
        for _ in range(40):
            audio.transfer(data, data.copy(), 1920, None, None)
        self.assertEqual(len(audio.incoming), 4)

    def test_control(self):
        ctrl = worker.Control()
        with patch("select.select", return_value=([0], [], [])), patch("worker.emit"), \
                patch("os.read", side_effect=[b"mu", b"te\n", b"resume\n", b""]):
            ctrl.read()
            self.assertFalse(ctrl.muted)
            ctrl.read()
            self.assertTrue(ctrl.muted)
            ctrl.read()
            self.assertFalse(ctrl.muted)
            self.assertEqual(ctrl.read(), "stop")

    def test_mimi(self):
        def wait(get):
            for _ in range(200):
                data = get()
                if data is not None:
                    return data
                time.sleep(0.01)
            self.fail("Mimi timed out")
        root = Path(os.environ.get("OMNI_ROOT", Path.home()/".local/share/opencode-omni"))
        codec = rustymimi.StreamTokenizer(str(root / "moshiko" / worker.CODEC))
        codec.encode(np.zeros(1920, dtype=np.float32))
        encoded = wait(codec.get_encoded)
        self.assertEqual(encoded.shape, (8, 1))
        codec.decode(encoded.T.copy())
        self.assertEqual(wait(codec.get_decoded).shape, (1920,))


if __name__ == "__main__":
    unittest.main()
