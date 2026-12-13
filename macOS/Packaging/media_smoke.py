"""Verify that the signed app can rasterize a local PDF and import the resulting image."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def pdf_fixture():
    content = b"0.1 0.6 0.2 rg 15 15 70 70 re f\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /Resources << >> /MediaBox [0 0 100 100] /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream",
    ]
    data = b"%PDF-1.4\n"
    xref = b"0000000000 65535 f \n"
    for i, obj in enumerate(objects, 1):
        xref += b"%010d 00000 n \n" % len(data)
        data += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    return (
        data
        + b"xref\n0 5\n"
        + xref
        + b"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % len(data)
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "sample.pdf"
        source.write_bytes(pdf_fixture())
        out = Path(tmp) / "render"
        subprocess.run(
            [
                sys.argv[1],
                "media",
                str(source),
                "--out",
                str(out),
                "--prompt",
                "What color is the square?",
                "--expected",
                "green",
            ],
            check=True,
            timeout=75,
        )
        case = json.loads((out / "dataset.jsonl").read_text(encoding="utf8"))
        assert case["expected"] == "green" and case["image"] == "view-0.jpg"
        assert (out / case["image"]).read_bytes().startswith(b"\xff\xd8")
