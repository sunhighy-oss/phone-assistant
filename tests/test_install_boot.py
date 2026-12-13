import importlib.util
import unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('install_boot',Path(__file__).resolve().parents[1]/'scripts/install-termux-boot.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class BootChecksumTests(unittest.TestCase):
    def test_exact_official_filename_required(self):
        digest='a'*64
        self.assertEqual(module.expected_hash(digest+'  '+module.NAME),digest)
        self.assertEqual(module.expected_hash(digest+' *'+module.NAME),digest)
        with self.assertRaises(ValueError):module.expected_hash(digest+'  another.apk')
        with self.assertRaises(ValueError):module.expected_hash('invalid '+module.NAME)
