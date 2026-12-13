"""Produce a single versioned enclosure only after the pinned release key verifies."""
import base64
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def generate(image, version, private, public, signer):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or image.name != "LocalBench-arm64.dmg":
        raise ValueError("Unexpected release name")
    # sign_update keeps the signing key off the command line.
    raw = subprocess.check_output([signer, "--ed-key-file", "-", "-p", str(image)],
                                  input=private.strip() + "\n", text=True).strip()
    key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public, validate=True))
    key.verify(base64.b64decode(raw, validate=True), image.read_bytes())
    namespace = "http://www.andymatuschak.org/xml-namespaces/sparkle"
    ET.register_namespace("sparkle", namespace)
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "LocalBench"
    item = ET.SubElement(channel, "item")
    ET.SubElement(item, "title").text = f"LocalBench {version}"
    for tag, value in (("version", version), ("shortVersionString", version), ("minimumSystemVersion", "15.0")):
        ET.SubElement(item, f"{{{namespace}}}{tag}").text = value
    url = f"https://github.com/FLAMINGOFF/LocalBench/releases/download/v{version}/{image.name}"
    ET.SubElement(item, "enclosure", {"url": url, "length": str(image.stat().st_size),
                                     "type": "application/octet-stream", f"{{{namespace}}}edSignature": raw})
    ET.ElementTree(rss).write(str(image) + ".appcast.xml", encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    generate(Path(sys.argv[1]), sys.argv[2], os.environ.pop("LB_SPARKLE_PRIVATE_KEY"),
             os.environ["LB_SPARKLE_PUBLIC_KEY"], sys.argv[3])
