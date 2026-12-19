import tempfile
import unittest
from pathlib import Path
from pipeline import render, run, verify, digest


class TestPipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "source.mp4"
        self.dest = self.root / "r1"
        run("ffmpeg", "-v", "error", "-f", "lavfi", "-i",
            "color=0x00ff00:s=320x180:r=30:d=2,drawbox=x=90:y=60:w=80:h=60:c=red:t=fill",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-c:a", "aac", str(self.src))

    def test_round_trip_and_duplicate(self):
        old = digest(self.src)
        key = render(self.src, self.dest, 1, start=.25)
        self.assertEqual(verify(self.dest, key), key)
        self.assertRaises(ValueError, render, self.src, self.dest, 1)
        self.assertEqual(digest(self.src), old)

    def test_key_caption_vertical_audio(self):
        bg = self.root / "bg.ppm"
        bg.write_bytes(b"P6\n16 16\n255\n" + bytes([0, 0, 255])*256)
        sub = self.root / "sample.srt"
        sub.write_text("1\n00:00:00,000 --> 00:00:00,900\nSample\n")
        key = render(self.src, self.dest, 1, vertical=True, background=bg,
                     normalize=True, captions=sub)
        verify(self.dest, key)

    def test_wrong_receipt(self):
        render(self.src, self.dest, 1)
        self.assertRaises(ValueError, verify, self.dest, "0"*64)

    def test_mixed_or_corrupt(self):
        key = render(self.src, self.dest, 1)
        extra = self.dest / "old.mp4"
        extra.touch()
        self.assertRaises(ValueError, verify, self.dest, key)
        extra.unlink()
        video = self.dest / "review.mp4"
        video.write_bytes(b'x'*video.stat().st_size)
        self.assertRaises(ValueError, verify, self.dest, key)

    def test_short_input(self):
        self.assertRaises(ValueError, render, self.src, self.dest, 5)
        self.assertFalse(self.dest.exists())

    def test_negative_start(self):
        self.assertRaises(ValueError, render, self.src, self.dest, 1, -1)
