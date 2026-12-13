import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('apply_update',Path(__file__).resolve().parents[1]/'scripts/apply-update.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class UpdateTests(unittest.TestCase):
    def test_preserve_config_and_backup_then_reject_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); project=root/'project';project.mkdir();config=root/'config.json'
            original={'asr_audio_ctx':512,'speak':True,'music_dir':'/my/music'}
            config.write_text(json.dumps(original));(project/'old.py').write_text('x=1')
            stage=root/'stage1';stage.mkdir();(stage/'old.py').write_text('x=2')
            (stage/'manifest.json').write_text(json.dumps({'old.py':hashlib.sha256(b'x=2').hexdigest()}))
            backup=module.apply(stage,project,config)
            self.assertEqual(json.loads(config.read_text()),original)
            self.assertEqual((backup/'old.py').read_text(),'x=1')
            self.assertEqual((project/'old.py').read_text(),'x=2')
            (stage/'old.py').write_text('x=3')
            with self.assertRaises(ValueError):module.apply(stage,project,config)
            self.assertEqual((project/'old.py').read_text(),'x=2')
