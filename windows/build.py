"""Build the published x64 Windows installer with Go, NSIS, and embedded CPython."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
PYTHON = "3.13.17"
PYTHON_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
WEBVIEW_URL = (
    "https://msedge.sf.dl.delivery.mp.microsoft.com/filestreamingservice/files/"
    "9b528ab8-af1b-4197-aff0-5f4ef619d36e/MicrosoftEdgeWebview2Setup.exe"
)
WEBVIEW_SHA256 = "32b9a5803be0d338b20f3faf9bd0932bead82320158c03d3807eddca081494b4"
RELEASE = "0.3.0"
MODULES = {
    "github.com/jchv/go-webview2": "go-webview2",
    "github.com/jchv/go-winloader": "go-winloader",
    "golang.org/x/sys": "golang-x-sys",
}


def prepare_python(source, runtime):
    with ZipFile(source) as bundle:
        bundle.extractall(runtime)
    minor = "".join(PYTHON.split(".")[:2])
    (runtime / f"python{minor}._pth").write_text(f"python{minor}.zip\n.\n..\n", encoding="ascii")


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verified_download(path, url, checksum, cached=None):
    if cached is None:
        with urlopen(url, timeout=45) as response, path.open("wb") as output:
            shutil.copyfileobj(response, output)
    else:
        shutil.copyfile(cached, path)
    if sha256(path) != checksum:
        raise RuntimeError(f"{path.name} did not match the pinned SHA-256 digest.")
    return path


def bundle_notices(go, target):
    target.mkdir()
    for module, label in MODULES.items():
        output = subprocess.check_output([go, "mod", "download", "-json", module], cwd=HERE)
        folder = Path(json.loads(output)["Dir"])
        licence = next((folder / name for name in ("LICENSE", "LICENSE.txt", "LICENSE.md")
                        if (folder / name).is_file()), None)
        if licence is None:
            raise RuntimeError(f"No bundled licence found for {module}.")
        shutil.copyfile(licence, target / f"{label}.txt")
        if (folder / "PATENTS").is_file():
            shutil.copyfile(folder / "PATENTS", target / f"{label}-patents.txt")
    go_root = subprocess.check_output([go, "env", "GOROOT"], cwd=HERE, text=True).strip()
    shutil.copyfile(Path(go_root) / "LICENSE", target / "go.txt")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--go", default="go")
    parser.add_argument("--makensis", default="makensis")
    parser.add_argument("--python-zip", type=Path)
    parser.add_argument("--webview-bootstrapper", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    binary = output / "JesseAI-Setup-x64.exe"
    with tempfile.TemporaryDirectory(prefix="jesse-build-", dir=output) as folder:
        staging = Path(folder)
        payload = staging / "payload"
        payload.mkdir()
        python_url = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
        python = verified_download(staging / "python-embed.zip", python_url, PYTHON_SHA256, args.python_zip)
        prepare_python(python, payload / "runtime")
        webview = verified_download(staging / "MicrosoftEdgeWebview2Setup.exe",
                                    WEBVIEW_URL, WEBVIEW_SHA256, args.webview_bootstrapper)
        shutil.copytree(HERE.parent / "jesse", payload / "jesse",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        subprocess.run([
            args.go, "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
            f"-ldflags=-H=windowsgui -s -w -X main.appVersion={RELEASE}",
            "-o", str(payload / "JesseAI.exe"), ".",
        ], cwd=HERE, env={**os.environ, "GOOS": "windows", "GOARCH": "amd64", "CGO_ENABLED": "0"}, check=True)
        bundle_notices(args.go, payload / "licences")
        option = "/" if os.name == "nt" else "-"
        subprocess.run([
            args.makensis, f"{option}DOUTPUT={staging / binary.name}",
            f"{option}DPAYLOAD={payload}", f"{option}DVERSION={RELEASE}",
            f"{option}DWEBVIEW={webview}",
            str(HERE / "installer.nsi"),
        ], check=True)
        (staging / binary.name).replace(binary)
    (output / (binary.name + ".sha256")).write_text(
        f"{sha256(binary)}  {binary.name}\n", encoding="ascii",
    )


if __name__ == "__main__":
    main()
