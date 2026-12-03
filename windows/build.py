"""Build the published x64 Windows installer with Go, NSIS, and embedded CPython."""

import argparse
import hashlib
import json
import os
import runpy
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
RELEASE = runpy.run_path(str(HERE.parent / "jesse" / "__init__.py"))["__version__"]
LLAMA_TAG = "b12845"
LLAMA_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_TAG}/llama-{LLAMA_TAG}-bin-win-cpu-x64.zip"
LLAMA_SHA256 = "0e6d18f59279131ba101d7ec8d6000cdf7bd8700a448874659a1808ed0b9c6a0"
LLAMA_LICENSE_URL = f"https://raw.githubusercontent.com/ggml-org/llama.cpp/{LLAMA_TAG}/LICENSE"
LLAMA_LICENSE_SHA256 = "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d"
PYPDF_URL = "https://files.pythonhosted.org/packages/9d/b5/36b52010264f40f35fcd469f62586c0d88753c16682f2e156c42347f884b/pypdf-7.2.0-py3-none-any.whl"
PYPDF_SHA256 = "5edb9b033dd55cecead9303370e6854c1a3b979669bde1c46024cde0228405b1"
CRT_SHA256 = "1f177a986dff31a0633172629f669602b7af6ad97cd99f1270950d64c48ae9d8"
CRT_URL = (
    "https://download.visualstudio.microsoft.com/download/pr/aad09a18-fd5d-45d3-91e5-9fc87e932d9f/"
    f"{CRT_SHA256}/Microsoft.VC.14.53.CRT.Redist.X64.base.vsix"
)
SD_URL = (
    "https://github.com/leejet/stable-diffusion.cpp/releases/download/"
    "master-1158-b3319c0/sd-master-b3319c0-bin-win-cpu-x64.zip"
)
SD_SHA256 = "100ddf7399cdd90df16b1d257ff71febaad041583c05df673f6234c52994e74d"
TAESD_URL = (
    "https://huggingface.co/madebyollin/taesd/resolve/"
    "614f76814bbe30edbe2e627ace1c2234c81a2c0e/diffusion_pytorch_model.safetensors"
)
TAESD_SHA256 = "db169d69145ec4ff064e49d99c95fa05d3eb04ee453de35824a6d0f325513549"
TAESD_LICENSE_URL = "https://raw.githubusercontent.com/madebyollin/taesd/fdbae2df989db95761f482efb8977e1182fb68d2/LICENSE"
TAESD_LICENSE_SHA256 = "261497cf8e9ed613ed1fa5ddf48af32cdf50545b2ccd9edd7eacc91fb9255d6e"
MODULES = {
    "github.com/jchv/go-webview2": "go-webview2",
    "github.com/jchv/go-winloader": "go-winloader",
    "golang.org/x/sys": "golang-x-sys",
    "github.com/tetratelabs/wazero": "wazero",
}


def prepare_python(source, runtime):
    with ZipFile(source) as bundle:
        bundle.extractall(runtime)
    minor = "".join(PYTHON.split(".")[:2])
    (runtime / f"python{minor}._pth").write_text(f"python{minor}.zip\n.\n..\n", encoding="ascii")


def prepare_llama(source, crt, runtime):
    runtime.mkdir()
    with ZipFile(source) as bundle:
        for name in bundle.namelist():
            if "/" in name:
                continue
            shared = name.endswith(".dll") and not name.endswith("-impl.dll") and name != "ggml-rpc.dll"
            if shared or name in ("llama-server.exe", "llama-server-impl.dll", "LICENSE-LLVM-OpenMP"):
                bundle.extract(name, runtime)
    with ZipFile(crt) as bundle:
        for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
            member, = (item for item in bundle.namelist() if item.endswith("/Microsoft.VC145.CRT/" + name))
            (runtime / name).write_bytes(bundle.read(member))


SQLITE_VEC_URL = "https://files.pythonhosted.org/packages/42/89/81b2907cda14e566b9bf215e2ad82fc9b349edf07d2010756ffdb902f328/sqlite_vec-0.1.9-py3-none-win_amd64.whl"
SQLITE_VEC_HASH = "4a28dc12fa4b53d7b1dced22da2488fade444e96b5d16fd2d698cd670675cf32"


def prepare_vec(source, payload):
    with ZipFile(source) as bundle:
        for name in ("sqlite_vec/__init__.py", "sqlite_vec/vec0.dll"):
            bundle.extract(name, payload)
    for notice in (HERE / "notices").glob("sqlite-vec-*.txt"):
        shutil.copyfile(notice, payload / "licences" / notice.name)


def prepare_pdf(source, payload):
    # Pure Python: the embedded runtime imports this from its existing parent path.
    with ZipFile(source) as bundle:
        for name in bundle.namelist():
            if name.startswith('pypdf/') and '..' not in Path(name).parts:
                bundle.extract(name, payload)
        licence, = (name for name in bundle.namelist() if name.endswith('.dist-info/licenses/LICENSE'))
        (payload / 'licences' / 'pypdf.txt').write_bytes(bundle.read(licence))


def prepare_diffusion(source, payload):
    engine = payload / "diffusion"
    engine.mkdir()
    with ZipFile(source) as bundle:
        for name in bundle.namelist():
            if "/" in name or "\\" in name:
                continue
            if name.endswith(".dll") or name == "sd-cli.exe":
                bundle.extract(name, engine)
            elif name.endswith(".txt"):
                (payload / "licences" / ("diffusion-" + name)).write_bytes(bundle.read(name))
    if not (engine / "sd-cli.exe").is_file():
        raise RuntimeError("The bundled image generator is missing.")
    for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copyfile(payload / "llama" / name, engine / name)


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
    output = subprocess.check_output([go, 'list', '-deps', '-f', '{{if .Module}}{{.Module.Path}} {{.Module.Dir}}{{end}}', '.'],
                                     cwd=HERE, text=True, env={**os.environ, 'GOOS':'windows', 'GOARCH':'amd64', 'CGO_ENABLED':'0'})
    modules = dict(line.split(' ', 1) for line in output.splitlines() if line.strip())
    for module, location in modules.items():
        if module == 'jesse-ai/desktop':
            continue
        folder = Path(location)
        label = MODULES.get(module, module.replace('/', '_'))
        licence = next((folder / name for name in ("LICENSE", "LICENSE.txt", "LICENSE.md", 'COPYING', 'LICENSE-MIT', 'LICENSE-2.0')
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
    parser.add_argument("--llama-zip", type=Path)
    parser.add_argument("--llama-license", type=Path)
    parser.add_argument("--pypdf-wheel", type=Path)
    parser.add_argument("--crt-zip", type=Path)
    parser.add_argument("--diffusion-zip", type=Path)
    parser.add_argument("--taesd", type=Path)
    parser.add_argument("--taesd-license", type=Path)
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
        llama = verified_download(staging / "llama.zip", LLAMA_URL, LLAMA_SHA256, args.llama_zip)
        crt = verified_download(staging / "crt.zip", CRT_URL, CRT_SHA256, args.crt_zip)
        prepare_llama(llama, crt, payload / "llama")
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
        prepare_vec(verified_download(staging / "vec.whl", SQLITE_VEC_URL, SQLITE_VEC_HASH), payload)
        pdf_reader = verified_download(staging / 'pypdf.whl', PYPDF_URL, PYPDF_SHA256, args.pypdf_wheel)
        prepare_pdf(pdf_reader, payload)
        diffusion = verified_download(staging / "diffusion.zip", SD_URL, SD_SHA256, args.diffusion_zip)
        prepare_diffusion(diffusion, payload)
        verified_download(payload / "diffusion" / "taesd.safetensors", TAESD_URL, TAESD_SHA256, args.taesd)
        verified_download(payload / "licences" / "taesd.txt",
                          TAESD_LICENSE_URL, TAESD_LICENSE_SHA256, args.taesd_license)
        verified_download(payload / "licences" / "llama.cpp.txt",
                          LLAMA_LICENSE_URL, LLAMA_LICENSE_SHA256, args.llama_license)
        option = "/" if os.name == "nt" else "-"
        subprocess.run([
            args.makensis, f"{option}DOUTPUT={staging / binary.name}",
            f"{option}DPAYLOAD={payload}", f"{option}DVERSION={RELEASE}",
            f"{option}DWEBVIEW={webview}",
            f"{option}DLEGACY_LAUNCHER={HERE.parent / 'Start-Jesse.ps1'}",
            str(HERE / "installer.nsi"),
        ], check=True)
        (staging / binary.name).replace(binary)
    (output / (binary.name + ".sha256")).write_text(
        f"{sha256(binary)}  {binary.name}\n", encoding="ascii",
    )


if __name__ == "__main__":
    main()
