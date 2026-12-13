import hashlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
try:
    spec=importlib.util.spec_from_file_location('adb_vision',SCRIPTS/'adb-vision.py')
    usb=importlib.util.module_from_spec(spec);spec.loader.exec_module(usb)
finally:sys.path.pop(0)
installer=usb.installer


class VisionInstallTests(unittest.TestCase):
    def test_local_copy_checks_hash_and_preserves_existing_on_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'source.gguf';target=Path(folder)/'installed/model.gguf'
            source.write_bytes(b'correct model');digest=hashlib.sha256(source.read_bytes()).hexdigest()
            installer.install_local(source,target,digest)
            self.assertEqual(target.read_bytes(),source.read_bytes())
            source.write_bytes(b'corrupted')
            with self.assertRaises(ValueError):installer.install_local(source,target,digest)
            self.assertEqual(target.read_bytes(),b'correct model')
    def test_offline_mac_install_never_downloads_and_rejects_missing_files(self):
        with tempfile.TemporaryDirectory() as folder:
            model=Path(folder)/'model.gguf';model.write_bytes(b'model')
            artifacts=[(model.name,hashlib.sha256(b'model').hexdigest(),'vision_model_file')]
            with patch.object(installer,'ARTIFACTS',artifacts),patch.object(usb.subprocess,'run') as run:
                usb.cached_download('https://example.invalid',folder,True);run.assert_not_called()
                model.unlink()
                with self.assertRaises(ValueError):usb.cached_download('https://example.invalid',folder,True)
                run.assert_not_called()
    def test_completed_partial_file_is_reused_without_network(self):
        with tempfile.TemporaryDirectory() as folder:
            partial=Path(folder)/'model.gguf.part';partial.write_bytes(b'model')
            artifacts=[('model.gguf',hashlib.sha256(b'model').hexdigest(),'vision_model_file')]
            with patch.object(installer,'ARTIFACTS',artifacts),patch.object(usb.subprocess,'run') as run:
                usb.cached_download('https://example.invalid',folder);run.assert_not_called()
            self.assertTrue((Path(folder)/'model.gguf').exists());self.assertFalse(partial.exists())

    def test_reader_backend_restarts_even_when_vision_download_fails(self):
        import shutil
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            project=Path(folder);scripts=project/'scripts';scripts.mkdir()
            shutil.copy2(SCRIPTS/'setup-reader-vision.sh',scripts/'setup-reader-vision.sh')
            (scripts/'install-reading-support.sh').write_text('exit 0\n')
            (scripts/'install-vision.py').write_text('raise SystemExit(1)\n')
            marker=project/'restarted'
            (scripts/'service.sh').write_text('echo restart > "'+str(marker)+'"\n')
            config=project/'config.json';config.write_text('{}')
            result=subprocess.run(['bash',str(scripts/'setup-reader-vision.sh'),'--config',str(config)],capture_output=True,text=True)
            self.assertEqual(result.returncode,1)
            self.assertTrue(marker.exists());self.assertIn('朗读已就绪',result.stdout)
