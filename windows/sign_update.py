"""Create a signed update manifest for an already published Windows installer."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--installer", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"(0|[1-9][0-9]{0,5})(\.(0|[1-9][0-9]{0,5})){2}", args.version):
        parser.error("Expected a numeric major.minor.patch version.")
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        parser.error("Expected the full installer commit SHA.")
    size = args.installer.stat().st_size
    if not 0 < size <= 100 * 1024 * 1024:
        parser.error("Installer must be at most 100 MiB.")
    with args.installer.open("rb") as package:
        digest = hashlib.file_digest(package, "sha256").hexdigest()
    payload = json.dumps({
        "version": args.version, "commit": args.commit, "size": size, "sha256": digest,
    }, separators=(",", ":")).encode("ascii")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "manifest.json"
        source.write_bytes(payload)
        signature = subprocess.check_output([
            "openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(args.key), "-in", str(source),
        ])
    envelope = {"manifest": base64.b64encode(payload).decode("ascii"),
                "signature": base64.b64encode(signature).decode("ascii")}
    args.output.write_text(json.dumps(envelope) + "\n", encoding="ascii")


if __name__ == "__main__":
    main()
