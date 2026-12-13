import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from unittest.mock import patch
from assistant.request import request_json

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('vision_report',ROOT/'scripts/adb-vision-report.py')
report=importlib.util.module_from_spec(spec);spec.loader.exec_module(report)


class VisionDiagnosticsTests(unittest.TestCase):
    def test_model_http_error_retains_actual_server_reason(self):
        error=HTTPError('http://127.0.0.1:8082',400,'Bad Request',{},io.BytesIO(json.dumps({'error':{'message':'image token count exceeds context size'}}).encode()))
        with patch('assistant.request.urlopen',side_effect=error):
            with self.assertRaisesRegex(ValueError,'HTTP 400.*image token count exceeds context size'):
                request_json('http://127.0.0.1:8082/v1/chat/completions',b'{}')
    def test_connect_failure_is_distinct_from_model_rejection(self):
        with patch('assistant.request.urlopen',side_effect=URLError('Connection refused')):
            with self.assertRaisesRegex(ValueError,'无法连接.*Connection refused'):
                request_json('http://127.0.0.1:8082/v1/chat/completions',b'{}')
    def test_log_collection_is_read_only_and_filters_vision_tasks(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();config=root/"config's.json"
            model=root/'model.gguf';model.write_bytes(b'GGUF-test')
            config.write_text(json.dumps({'vision_model_file':str(model),'vision_mmproj':str(model)}))
            original=config.read_bytes()
            (data/'vision.log').write_text('error: model architecture not supported\n')
            (data/'tasks.jsonl').write_text(json.dumps({'text':'拍照辨物','state':'failed','error':'failed','options':{'action':'describe'}})+'\n'+json.dumps({'text':'普通对话','mode':'text'})+'\n')
            result=subprocess.run([sys.executable,'-c',report.diagnostic_source(str(config),True)],capture_output=True,text=True,check=True)
            collected=json.loads(result.stdout)
            self.assertEqual(len(collected['vision_tasks']),1)
            self.assertIn('not supported',collected['logs']['vision.log']['tail'])
            self.assertEqual(collected['models']['vision_model_file']['bytes'],9)
            self.assertEqual(config.read_bytes(),original)
            self.assertEqual(model.read_bytes(),b'GGUF-test')
            self.assertEqual(len(collected['models']['vision_mmproj']['sha256']),64)

    def test_vision_timeout_reaches_http_transport(self):
        with patch('assistant.request.urlopen',return_value=io.BytesIO(b'{"choices":[]}')) as open_request:
            self.assertEqual(request_json('http://127.0.0.1:8082',b'{}',600),{'choices':[]})
            self.assertEqual(open_request.call_args.kwargs['timeout'],600)
        with patch('assistant.request.urlopen',side_effect=TimeoutError()):
            with self.assertRaisesRegex(ValueError,'600秒'):
                request_json('http://127.0.0.1:8082',b'{}',600)
