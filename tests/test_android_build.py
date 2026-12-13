import hashlib
import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('android_build',Path(__file__).resolve().parents[1]/'scripts/android-build.py')
build=importlib.util.module_from_spec(spec);spec.loader.exec_module(build)


class AndroidBuildTests(unittest.TestCase):
    def test_download_requires_hash_and_preserves_verified_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'tool.zip';target.write_bytes(b'verified')
            digest=hashlib.sha256(b'verified').hexdigest()
            with patch.object(build,'urlopen',side_effect=AssertionError('cache must not download')):
                build.download('https://example.invalid/tool.zip',target,digest)
                with self.assertRaises(ValueError):build.download('https://example.invalid/tool.zip',target,'')
            self.assertEqual(target.read_bytes(),b'verified')
    def test_corrupt_download_is_not_installed(self):
        import io
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'tool.zip'
            with patch.object(build,'urlopen',return_value=io.BytesIO(b'corrupt')):
                with self.assertRaisesRegex(ValueError,'SHA256'):build.download('https://example.invalid/tool.zip',target,'0'*64)
            self.assertFalse(target.exists());self.assertFalse(target.with_suffix('.zip.part').exists())
    def test_zip_rejects_path_escape_and_restores_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            archive=Path(folder)/'tool.zip';out=Path(folder)/'out'
            with zipfile.ZipFile(archive,'w') as bundle:bundle.writestr('../escape','bad')
            with self.assertRaisesRegex(ValueError,'越界'):build.unzip(archive,out)
            self.assertFalse((Path(folder)/'escape').exists())
            with zipfile.ZipFile(archive,'w') as bundle:
                item=zipfile.ZipInfo('tool/bin/run');item.external_attr=0o100755<<16;bundle.writestr(item,'run')
            build.unzip(archive,out)
            self.assertTrue((out/'tool/bin/run').stat().st_mode&0o111)
    def test_native_language_options_match_server_allowlist(self):
        import re
        from assistant.core import TRANSLATION_LANGUAGES
        source=(build.ROOT/'android/app/src/main/java/local/phone/assistant/MainActivity.java').read_text()
        # Public UI contract: each accepted target must be selectable in the native App.
        codes=re.search(r'LANG_CODES = \{([^}]+)',source)
        values=re.findall(r'"([a-z]+)"',codes.group(1))
        self.assertEqual(set(values),{'auto'}|set(TRANSLATION_LANGUAGES))
