"""Verify vendor tooling and refuse a tampered update with a disposable key."""
import base64
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from appcast import generate


def main(signer, folder):
    key = Ed25519PrivateKey.generate()
    public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
    private = base64.b64encode(key.private_bytes_raw()).decode()
    (folder / "test-key.txt").write_text(public)
    dmg = folder / "LocalBench-arm64.dmg"
    dmg.write_bytes(b"Disposable signing test only")
    generate(dmg, "0.0.1", private, public, signer)
    enclosure = ET.parse(str(dmg) + ".appcast.xml").find("./channel/item/enclosure")
    signature = base64.b64decode(enclosure.attrib["{http://www.andymatuschak.org/xml-namespaces/sparkle}edSignature"])
    key.public_key().verify(signature, dmg.read_bytes())
    try:
        key.public_key().verify(signature, dmg.read_bytes() + b"x")
    except InvalidSignature:
        return
    raise AssertionError("Modified update was accepted")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
