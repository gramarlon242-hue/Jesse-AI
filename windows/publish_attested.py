"""Prepare immutable installers and publish only a verified keyless update envelope."""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
RAW = 'https://raw.githubusercontent.com/gramarlon242-hue/Jesse-AI/'
MANIFEST = 'latest-v2.json'
MAX_INSTALLER = 100 * 1024 * 1024


def git(folder, *args, capture=False):
    result = subprocess.run(['git', '-c', 'credential.helper=!gh auth git-credential', *args],
                            cwd=folder, check=True, text=True, capture_output=capture)
    return result.stdout.strip() if capture else None


def sha256(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def prepare(remote, version, dist, state):
    if not re.fullmatch(r'(0|[1-9][0-9]{0,5})(\.(0|[1-9][0-9]{0,5})){2}', version):
        raise ValueError('Gebruik een numeriek major.minor.patch-versienummer.')
    source = dist / 'JesseAI-Setup-x64.exe'
    size, digest = source.stat().st_size, sha256(source)
    with source.open('rb') as file:
        header = file.read(2)
    if not 0 < size <= MAX_INSTALLER or header != b'MZ':
        raise ValueError('Ongeldig of te groot Windows-installatiebestand.')
    if (dist / (source.name + '.sha256')).read_text().strip() != f'{digest}  {source.name}':
        raise ValueError('Het controlebestand hoort niet bij deze installer.')
    state.mkdir(parents=True, exist_ok=False)
    checkout = state / 'downloads'
    git(state, 'clone', '--quiet', '--depth', '1', '--filter=blob:none', '--no-checkout',
        '--branch', 'windows-downloads', remote, str(checkout))
    git(checkout, 'sparse-checkout', 'set', '--no-cone', '/' + MANIFEST)
    git(checkout, 'checkout', '--quiet', 'windows-downloads')
    if subprocess.run(['git', 'cat-file', '-e', f'HEAD:v{version}/{source.name}'], cwd=checkout,
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        raise ValueError(f'Versie {version} bestaat al. Verhoog de versie; bestaande installers worden nooit overschreven.')
    git(checkout, 'config', 'user.name', 'Jesse AI')
    git(checkout, 'config', 'user.email', '297714112+gramarlon242-hue@users.noreply.github.com')
    destination = checkout / ('v' + version)
    destination.mkdir()
    shutil.copyfile(source, destination / source.name)
    shutil.copyfile(dist / (source.name + '.sha256'), destination / (source.name + '.sha256'))
    git(checkout, 'add', '--sparse', 'v' + version)
    git(checkout, 'commit', '--quiet', '-m', f'Package Jesse AI {version} for Windows')
    commit = git(checkout, 'rev-parse', 'HEAD', capture=True)
    payload = {'version': version, 'commit': commit, 'size': size, 'sha256': digest}
    manifest = dist / 'jesse-update.json'
    manifest.write_text(json.dumps(payload, separators=(',', ':')), encoding='ascii')
    (state / 'state.json').write_text(json.dumps({'manifest': str(manifest.resolve()), 'payload': payload}), encoding='utf-8')
    if target := os.environ.get('GITHUB_OUTPUT'):
        with open(target, 'a', encoding='utf-8') as file:
            file.write(f'manifest={manifest.resolve()}\ncommit={commit}\n')
    return payload


def make_envelope(manifest, attestation):
    if len(manifest) > 4096 or not isinstance(attestation, dict):
        raise ValueError('Ongeldige manifestinhoud of ondertekening.')
    encoded = json.dumps({'manifest': base64.b64encode(manifest).decode('ascii'),
                          'attestation': attestation}, separators=(',', ':')).encode('utf-8') + b'\n'
    if len(encoded) > 256 * 1024:
        raise ValueError('De updateondertekening is te groot.')
    return encoded


def confirm_download(payload, *, attempts=10):
    address = f'{RAW}{payload["commit"]}/v{payload["version"]}/JesseAI-Setup-x64.exe'
    for attempt in range(attempts):
        try:
            # Raw GitHub may briefly cache a 404 immediately after a new commit.
            # A fresh delivery URL still has to match the attested size and hash.
            with urlopen(address + '?verify=' + str(time.time_ns()), timeout=90) as response:
                digest, count = hashlib.sha256(), 0
                while chunk := response.read(1024 * 1024):
                    count += len(chunk)
                    if count > payload['size']:
                        raise ValueError('De gepubliceerde installer is te groot.')
                    digest.update(chunk)
            if count == payload['size'] and digest.hexdigest() == payload['sha256']:
                return
        except (OSError, ValueError):
            pass
        if attempt + 1 < attempts:
            time.sleep(10)
    raise ValueError('De exacte installer is niet downloadbaar; de update wordt niet uitgerold.')


def publish(state, bundle, go='go'):
    record = json.loads((state / 'state.json').read_text(encoding='utf-8'))
    manifest = Path(record['manifest']).read_bytes()
    if json.loads(manifest) != record['payload']:
        raise ValueError('Het manifest is sinds voorbereiden veranderd.')
    checkout = state / 'downloads'
    envelope = make_envelope(manifest, json.loads(bundle.read_text(encoding='utf-8')))
    temporary = state / 'verified-envelope.json'
    temporary.write_bytes(envelope)
    # Exactly the verifier embedded in the installed app; no publisher-only bypass.
    subprocess.run([go, 'run', './cmd/verify-update', str(temporary.resolve())], cwd=HERE, check=True)
    if git(checkout, 'rev-parse', 'HEAD', capture=True) != record['payload']['commit']:
        raise ValueError('De installercommit is sinds ondertekenen veranderd.')
    git(checkout, 'push', '--quiet', 'origin', 'HEAD:windows-downloads')
    confirm_download(record['payload'])
    (checkout / MANIFEST).write_bytes(envelope)
    git(checkout, 'add', '--sparse', MANIFEST)
    git(checkout, 'commit', '--quiet', '-m', f'Roll out attested Jesse {record["payload"]["version"]} update')
    git(checkout, 'push', '--quiet', 'origin', 'HEAD:windows-downloads')
    print('Automatische update gepubliceerd:', record['payload']['version'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    first = commands.add_parser('prepare')
    first.add_argument('--remote', required=True)
    first.add_argument('--version', required=True)
    first.add_argument('--dist', type=Path, required=True)
    first.add_argument('--state', type=Path, required=True)
    last = commands.add_parser('publish')
    last.add_argument('--state', type=Path, required=True)
    last.add_argument('--bundle', type=Path, required=True)
    last.add_argument('--go', default='go')
    args = parser.parse_args()
    if args.command == 'prepare':
        prepare(args.remote, args.version, args.dist.resolve(), args.state.resolve())
    else:
        publish(args.state.resolve(), args.bundle.resolve(), args.go)


if __name__ == '__main__':
    main()
