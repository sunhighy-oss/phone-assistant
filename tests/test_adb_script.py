import importlib.util
import json
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('adb_device', Path(__file__).resolve().parents[1] / 'scripts/adb-device.py')
adb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adb)


class ADBQuotingTests(unittest.TestCase):
    def test_python_survives_outer_and_inner_shell_quotes(self):
        sources = ["import json,ssl,sqlite3; print('base modules OK')",
                   'print("spaces and quotes: \'hello\'")',
                   "print('literal $HOME and `id`')"]
        for source in sources:
            command = adb.python_command(source)
            remote = adb.termux_command(command)
            # Emulate Android shell parsing the run-as invocation.
            argv = shlex.split(remote)
            self.assertEqual(argv[:4], ['run-as', 'com.termux', '/system/bin/sh', '-c'])
            script = argv[4][len(adb.ENV):]
            inner = shlex.split(script)
            self.assertEqual(inner, ['python', '-c', source])
            result = subprocess.run([sys.executable] + inner[1:], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_binary_upload_keeps_stdin_free(self):
        script = "mkdir -p '/a path' && tar -xz -C '/a path'"
        self.assertEqual(shlex.split(adb.termux_command(script))[4], adb.ENV + script)
