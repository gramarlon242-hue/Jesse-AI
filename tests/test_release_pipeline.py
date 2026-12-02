"""Publishing must authenticate before pushing and preserve the old update channel."""
import base64
import hashlib
import importlib.util
import io
import json
import subprocess
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError


def load(name):
    source = Path(__file__).resolve().parents[1] / 'windows' / (name + '.py')
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publisher = load('publish_attested')
release_check = load('release_check')


class ReleasePipeline(TestCase):
    def fixture(self, root):
        bare, seed, dist = root/'remote.git', root/'seed', root/'dist'
        def git(folder,*args):
            return subprocess.check_output(['git',*args],cwd=folder,stderr=subprocess.DEVNULL,text=True).strip()
        git(root,'init','--bare',str(bare))
        git(root,'clone',str(bare),str(seed))
        git(seed,'checkout','-b','windows-downloads')
        git(seed,'config','user.name','Jesse test')
        git(seed,'config','user.email','test@example.invalid')
        legacy=b'{"old-signed-channel":"preserve this exact content"}\n'
        (seed/'latest.json').write_bytes(legacy)
        git(seed,'add','latest.json');git(seed,'commit','-m','Initial signed channel')
        git(seed,'push','origin','windows-downloads')
        dist.mkdir()
        installer=b'MZfixture installer'
        (dist/'JesseAI-Setup-x64.exe').write_bytes(installer)
        (dist/'JesseAI-Setup-x64.exe.sha256').write_text(hashlib.sha256(installer).hexdigest()+'  JesseAI-Setup-x64.exe\n')
        return bare,dist,legacy,git

    def test_prepare_does_not_publish_and_invalid_attestation_cannot_push(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            bare,dist,legacy,git=self.fixture(root)
            before=git(root,'--git-dir',str(bare),'rev-parse','windows-downloads')
            state=root/'state'
            with patch.dict('os.environ',{'GITHUB_OUTPUT':str(root/'outputs')},clear=False):
                result=publisher.prepare(bare.as_uri(),'0.7.20',dist,state)
            self.assertEqual(git(root,'--git-dir',str(bare),'rev-parse','windows-downloads'),before)
            self.assertEqual(git(state/'downloads','show','HEAD:latest.json').encode()+b'\n',legacy)
            self.assertEqual(json.loads((dist/'jesse-update.json').read_text()),result)
            self.assertEqual(result['commit'],git(state/'downloads','rev-parse','HEAD'))
            bundle=root/'bundle.json';bundle.write_text('{}')
            with patch.object(publisher.subprocess,'run',side_effect=subprocess.CalledProcessError(1,['go','run'])):
                with self.assertRaises(subprocess.CalledProcessError):
                    publisher.publish(state,bundle)
            self.assertEqual(git(root,'--git-dir',str(bare),'rev-parse','windows-downloads'),before)

    def test_published_version_is_never_overwritten(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            bare,dist,legacy,git=self.fixture(root)
            publisher.prepare(bare.as_uri(),'0.7.20',dist,root/'first')
            git(root/'first/downloads','push','origin','HEAD:windows-downloads')
            with self.assertRaisesRegex(ValueError,'bestaat al'):
                publisher.prepare(bare.as_uri(),'0.7.20',dist,root/'second')

    def test_download_size_and_hash_both_have_to_match(self):
        expected=b'MZactual installer'
        payload={'version':'0.7.20','commit':'a'*40,'size':len(expected),'sha256':hashlib.sha256(expected).hexdigest()}
        with patch.object(publisher,'urlopen',return_value=io.BytesIO(expected)):
            publisher.confirm_download(payload,attempts=1)
        for content in (expected+b'x',expected[:-1],b'x'*len(expected)):
            with patch.object(publisher,'urlopen',return_value=io.BytesIO(content)),self.assertRaises(ValueError):
                publisher.confirm_download(payload,attempts=1)
        with patch.object(publisher,'urlopen',side_effect=[HTTPError('x',404,'Not found',{},None),io.BytesIO(expected)]) as fetch,patch.object(publisher.time,'sleep'):
            publisher.confirm_download(payload,attempts=2)
        first,second=(call.args[0] for call in fetch.call_args_list)
        self.assertNotEqual(first,second)
        self.assertEqual(first.split('?')[0],second.split('?')[0])

    def test_envelope_is_bound_to_exact_manifest_bytes_and_size_limited(self):
        manifest=b'{"version":"0.7.20"}'
        envelope=json.loads(publisher.make_envelope(manifest,{'test':'public proof'}))
        self.assertEqual(base64.b64decode(envelope['manifest']),manifest)
        with self.assertRaises(ValueError):publisher.make_envelope(b'x'*4097,{})
        with self.assertRaises(ValueError):publisher.make_envelope(manifest,{'proof':'x'*300000})

    def test_version_check_bootstraps_only_on_v2_404(self):
        payload=base64.b64encode(b'{"version":"0.7.17"}').decode()
        unavailable=HTTPError('https://example.invalid',404,'Not found',{},None)
        with patch.object(release_check,'urlopen',side_effect=[unavailable,io.BytesIO(json.dumps({'manifest':payload}).encode())]) as fetch,redirect_stdout(io.StringIO()) as output:
            release_check.check_version('gramarlon242-hue/Jesse-AI')
        self.assertIn('published=0.7.17',output.getvalue())
        self.assertIn('publish=true',output.getvalue())
        self.assertTrue(fetch.call_args_list[0].args[0].endswith('latest-v2.json'))
        self.assertTrue(fetch.call_args_list[1].args[0].endswith('latest.json'))
        with patch.object(release_check,'urlopen',side_effect=HTTPError('x',503,'Offline',{},None)),self.assertRaises(HTTPError):
            release_check.check_version('gramarlon242-hue/Jesse-AI')
