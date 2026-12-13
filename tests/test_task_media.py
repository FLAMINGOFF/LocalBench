import base64
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import task_media, tasks


class LocalMediaTests(unittest.TestCase):
    def test_word_and_character_errors(self):
        self.assertEqual(task_media.transcription("See YOU!", "see you"), {"wer": 0, "cer": 0})
        self.assertEqual(task_media.transcription("天氣", "天星"), {"wer": 1, "cer": 0.5})
        self.assertEqual(task_media.transcription("a b", "a x y b"), {"wer": 1, "cer": 1})
        self.assertEqual(task_media.transcription("a b", ""), {"wer": 1, "cer": 1})

    def test_wav_transcript_rubric(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "data.jsonl"
            path.write_text(
                json.dumps(
                    dict(prompt="Transcribe.", rubric="transcript", audio="sample.wav", expected="One two.")
                )
            )
            (folder / "sample.wav").write_bytes(base64.b64decode(tasks.build("audio", limit=1)[0]["audio"]))
            case = tasks.build("custom", dataset=path)[0]
            self.assertTrue(tasks.demo(case)["passed"])
            result = tasks.evaluate(case, lambda *_a, **_kw: dict(text="One ten"))
            self.assertFalse(result["passed"])
            self.assertEqual(result["details"]["wer"], 0.5)
            self.assertAlmostEqual(result["details"]["cer"], 2 / 6)

    def test_explicit_conversion_then_validation(self):
        # A JPEG marker fixture verifies the Python parser. CI runs a real PDF through macOS.
        jpeg = bytes.fromhex("ffd8ffc0000b080001000101011100ffda000201ffd9")

        def render(args, **kwargs):
            self.assertEqual(kwargs["timeout"], 60)
            src = Path(args[1])
            self.assertEqual(src.parent, kwargs["cwd"])
            for i in range(1 if src.suffix == ".pdf" else int(args[2])):
                (src.parent / f"view-{i}.jpg").write_bytes(jpeg)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(task_media, "_helper", return_value="helper"),
            patch.object(subprocess, "run", side_effect=render),
        ):
            for ext, data in (("mp4", b"\0\0\0\0ftyp"), ("pdf", b"%PDF-")):
                source = Path(tmp) / ("in." + ext)
                source.write_bytes(data)
                opts = dict(out=Path(tmp) / ext, prompt="What?", expected="OK")
                filename = tasks.convert_media(source, **opts)
                row = tasks.build("custom", dataset=filename)[0]
                self.assertEqual(len(row["images"]), 4 if ext == "mp4" else 1)
                with self.assertRaises(ValueError):
                    tasks.convert_media(source, **opts)

    def test_paths_and_input_types(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(subprocess, "run") as run:
            path = Path(tmp) / "sample.mp4"
            path.write_bytes(b"#EXTM3U")
            link = path.with_name("link.mp4")
            link.symlink_to(path)
            for name in (link, path, "https://example.com/a.mp4", "../item.pdf"):
                with self.assertRaises(ValueError):
                    tasks.convert_media(name, out=Path(tmp) / "out", prompt="Q", expected="A")
            run.assert_not_called()
