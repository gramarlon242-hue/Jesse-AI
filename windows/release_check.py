"""Checks for the automatic Windows release (used by .github/workflows/windows-release.yml).

version: print whether jesse/__init__.py holds a version newer than the published latest.json.
key:     confirm that the signing key matches the public key built into every Jesse app.
"""
import argparse
import base64
import json
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
MANIFEST = "https://raw.githubusercontent.com/{repo}/windows-downloads/latest.json"


def numbers(version):
    return tuple(int(part) for part in version.split("."))


def output(**values):
    lines = "".join(f"{key}={value}\n" for key, value in values.items())
    if target := os.environ.get("GITHUB_OUTPUT"):
        with open(target, "a", encoding="utf-8") as file:
            file.write(lines)
    print(lines, end="")


def check_version(repo):
    version = runpy.run_path(str(HERE.parent / "jesse" / "__init__.py"))["__version__"]
    with urlopen(MANIFEST.format(repo=repo), timeout=30) as response:
        envelope = json.load(response)
    published = json.loads(base64.b64decode(envelope["manifest"]))["version"]
    newer = numbers(version) > numbers(published)
    output(version=version, published=published, publish=str(newer).lower())
    if not newer:
        print(f"::notice::Versie {version} is niet nieuwer dan de gepubliceerde {published}; er wordt niets gepubliceerd. "
              "Verhoog __version__ in jesse/__init__.py om een update uit te brengen.")


def check_key(path):
    source = (HERE / "internal" / "updates" / "updates.go").read_text(encoding="utf-8")
    expected = re.search(r'DecodeString\("([A-Za-z0-9+/=]{44})"\)', source)[1]
    try:
        der = subprocess.run(["openssl", "pkey", "-in", str(path), "-pubout", "-outform", "DER"],
                             check=True, capture_output=True).stdout
    except (OSError, subprocess.CalledProcessError):
        sys.exit("::error::JESSE_UPDATE_KEY is geen geldige Ed25519-privésleutel in PEM-formaat.")
    actual = base64.b64encode(der[-32:]).decode("ascii")
    if actual != expected:
        sys.exit("::error::JESSE_UPDATE_KEY hoort niet bij de publieke sleutel in Jesse. Bestaande apps zouden deze "
                 "update weigeren. Zet de sleutel waarmee eerdere versies zijn ondertekend.")
    print("De sleutel past bij de publieke sleutel in Jesse.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("version").add_argument("--repo", required=True)
    sub.add_parser("key").add_argument("--key", required=True, type=Path)
    args = parser.parse_args()
    check_version(args.repo) if args.command == "version" else check_key(args.key)
