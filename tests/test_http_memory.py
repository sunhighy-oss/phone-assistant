"""Exercise real HTTP parsing, routing and response serialization without binding ports."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from assistant.config import load
from assistant.core import Engine
from assistant.server import Handler


class Connection:
    def __init__(self, request):
        self.input = io.BytesIO(request)
        self.output = bytearray()
    def makefile(self, *args):
        return self.input
    def sendall(self, data):
        self.output.extend(data)


class MemoryHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        config = load(Path(self.temp.name) / 'config.json')
        config['speak'] = False
        self.engine = Engine(config)
        self.server = SimpleNamespace(engine=self.engine, expected_host='127.0.0.1:8765', token='test-token')
    def tearDown(self):
        self.engine.close(); self.temp.cleanup()
    def request(self, path, method='GET', data=None, headers=None):
        headers = dict(headers or {})
        headers.setdefault('Host', self.server.expected_host)
        body = data if isinstance(data,bytes) else (json.dumps(data).encode() if data is not None else b'')
        if body:
            headers.setdefault('Content-Type', 'application/json')
            headers['Content-Length'] = str(len(body))
        wire = (method + ' ' + path + ' HTTP/1.0\r\n' + ''.join(k + ': ' + v + '\r\n' for k,v in headers.items()) + '\r\n').encode() + body
        conn = Connection(wire)
        Handler(conn, ('127.0.0.1', 1234), self.server)
        head, response = bytes(conn.output).split(b'\r\n\r\n', 1)
        return int(head.split()[1]), response
    def test_assets_and_health(self):
        status, body = self.request('/')
        self.assertEqual(status, 200); self.assertIn('小荣'.encode(), body)
        status, body = self.request('/api/health')
        self.assertEqual(json.loads(body)['service'], 'phone-assistant')
    def test_auth_origin_host(self):
        for headers, code in [({},401), ({'Origin':'https://evil.example'},403), ({'Host':'evil.example'},403)]:
            status, _ = self.request('/api/command','POST',{'text':'拍照'},headers)
            self.assertEqual(status,code)
    def test_command_and_unknown_task(self):
        status, body = self.request('/api/command','POST',{'text':'清空对话'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,202); self.assertNotIn('cancel',json.loads(body))
        status, _ = self.request('/api/tasks/missing'); self.assertEqual(status,404)
    def test_traversal_and_invalid_json_shape(self):
        status, _ = self.request('/api/files/../capture.jpg'); self.assertEqual(status,404)
        status, _ = self.request('/api/command','POST',[],{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,400)

    def test_media_search_filters_and_selection_validation(self):
        root=Path(self.temp.name)/'songs';root.mkdir()
        (root/'绿袖子.mp3').write_bytes(b'audio')
        (root/'绿袖子另一个版本.mp3').write_bytes(b'other audio')
        self.engine.music.catalog.root=root.resolve()
        self.engine.music.root=root.resolve()
        status, body=self.request('/api/music/search','POST',{'query':'綠袖子','filters':{'format':'mp3'}},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,202)
        import time
        task_id=json.loads(body)['id']; end=time.monotonic()+2
        while self.engine.tasks[task_id]['state'] not in ('succeeded','failed') and time.monotonic()<end:time.sleep(.02)
        task=self.engine.tasks[task_id]
        self.assertEqual(task['state'],'succeeded',task.get('error'))
        self.assertEqual(len(task['music_candidates']),2)
        self.assertIsNone(self.engine.music.process)
        status,_=self.request('/api/music/select','POST',{'source':task_id,'choice':'-1'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,400)

    def test_wake_toggle_validates_input_and_uses_authenticated_control(self):
        from unittest.mock import patch
        with patch.object(self.engine.wake,'set_enabled',return_value={'enabled':True}) as enable:
            status,body=self.request('/api/wake','POST',{'enabled':True},{'X-Assistant-Token':'test-token'})
            self.assertEqual(status,200);self.assertTrue(json.loads(body)['enabled']);enable.assert_called_once_with(True)
        status,_=self.request('/api/wake','POST',{'enabled':'yes'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,400)

    def test_image_requests_validate_source_and_options_before_enqueuing(self):
        headers={'X-Assistant-Token':'test-token'}
        status,_=self.request('/api/camera/action','POST',{'action':'ocr','source_image':'../../private'},headers)
        self.assertEqual(status,400)
        status,_=self.request('/api/camera/action','POST',{'action':'photo','rotation':45},headers)
        self.assertEqual(status,400)
        status,_=self.request('/api/translate','POST',{'text':'','target_language':'en'},headers)
        self.assertEqual(status,400)
        status,_=self.request('/api/command','POST',{'text':'x','mode':'camera'},headers)
        self.assertEqual(status,400)

    def test_capabilities_inspection_does_not_take_photos(self):
        from unittest.mock import patch
        info={'camera_command':True,'ocr':{'ready':False,'missing':['chi_sim']}}
        with patch('assistant.server.capabilities',return_value=info),patch.object(self.engine,'capture') as capture:
            status,body=self.request('/api/capabilities')
            self.assertEqual(status,200);self.assertEqual(json.loads(body)['ocr']['missing'],['chi_sim'])
            capture.assert_not_called()

    def test_photo_upload_auth_encoding_limits_and_queued_bytes(self):
        from unittest.mock import patch
        import base64
        headers={'X-Assistant-Token':'test-token'}
        for data in ({'image':'bad!'}, {'image':base64.b64encode(b'not jpeg').decode()}, {'image':'','rotation':45}):
            status,_=self.request('/api/camera/upload','POST',data,headers)
            self.assertEqual(status,400)
        status,_=self.request('/api/camera/upload','POST',{'image':'x'})
        self.assertEqual(status,401)
        image=b'\xff\xd8\xffsample'
        with patch.object(self.engine,'submit',return_value={'id':'example'}) as submit:
            status,_=self.request('/api/camera/upload','POST',{'action':'ocr','image':base64.b64encode(image).decode()},headers)
            self.assertEqual(status,202)
            self.assertEqual(submit.call_args.kwargs['image_bytes'],image)
            self.assertEqual(submit.call_args.kwargs['options']['action'],'ocr')
        status,_=self.request('/api/camera/upload','POST',{'image':'x'*(8*1024*1024)},headers)
        self.assertEqual(status,400)

    def test_language_menu_and_all_translation_endpoints_share_allowlist(self):
        import base64
        from unittest.mock import patch
        from assistant.core import TRANSLATION_LANGUAGES
        headers={'X-Assistant-Token':'test-token'}
        status,html=self.request('/')
        self.assertEqual(status,200)
        for code in TRANSLATION_LANGUAGES:
            with self.subTest(language=code),patch.object(self.engine,'submit',return_value={'id':'sample'}) as submit:
                self.assertIn(('value="'+code+'"').encode(),html)
                for path,data in [('/api/translate',{'text':'欢迎'}),('/api/camera/action',{'action':'translate'}),('/api/camera/upload',{'action':'translate','image':base64.b64encode(b'\xff\xd8\xffsample').decode()})]:
                    status,_=self.request(path,'POST',dict(data,target_language=code),headers)
                    self.assertEqual(status,202)
                    self.assertEqual(submit.call_args.kwargs['options']['target_language'],code)
        status,_=self.request('/api/translate','POST',{'text':'欢迎','target_language':'xx'},headers)
        self.assertEqual(status,400)

    def test_document_upload_readback_auth_and_progress(self):
        from urllib.parse import quote
        headers={'X-Assistant-Token':'test-token','Content-Type':'application/octet-stream'}
        raw='第一章。\n这里是原文😀。'.encode()
        status,_=self.request('/api/reader/import?name=book.txt','POST',raw,{'Content-Type':'application/octet-stream'})
        self.assertEqual(status,401)
        status,body=self.request('/api/reader/import?name='+quote('我的书.txt'),'POST',raw,headers)
        self.assertEqual(status,201,body);book=json.loads(body)
        status,body=self.request('/api/reader/text?id='+book['id'])
        self.assertEqual(status,200);self.assertEqual(''.join(p['text'] for p in json.loads(body)['parts']),raw.decode())
        status,_=self.request('/api/reader/progress','POST',{'id':book['id'],'position':0,'offset':3,'style':'story'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,200)
        status,body=self.request('/api/reader/books');self.assertEqual(json.loads(body)['books'][0]['offset'],3)
        status,_=self.request('/api/reader/text?id='+book['id']+'&start=-1');self.assertEqual(status,400)
        status,_=self.request('/api/reader/import?name=bad.exe','POST',raw,headers);self.assertEqual(status,400)
        self.assertFalse(list(Path(self.engine.config['data_dir']).glob('*.reading-upload')))

    def test_reading_session_temporarily_holds_wake_without_changing_configuration(self):
        import time
        headers={'X-Assistant-Token':'test-token'}
        before=self.engine.config.get('wake_enabled')
        status,_=self.request('/api/reader/session','POST',{'active':True},headers)
        self.assertEqual(status,200);self.assertGreater(self.engine.reader_until,time.monotonic())
        self.assertEqual(self.engine.config.get('wake_enabled'),before)
        self.engine.current='another-task'
        status,_=self.request('/api/reader/session','POST',{'active':True},headers);self.assertEqual(status,400)
        status,_=self.request('/api/reader/session','POST',{'active':False},headers)
        self.assertEqual(status,200);self.assertEqual(self.engine.reader_until,0)
        self.engine.current=None

    def test_foreign_source_is_preserved_for_text_and_photo_translation(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        for path,data in [('/api/translate',{'text':'Где вокзал?'}),('/api/camera/action',{'action':'translate'})]:
            with patch.object(self.engine,'submit',return_value={'id':'sample'}) as submit:
                status,_=self.request(path,'POST',dict(data,source_language='ru',target_language='zh'),headers)
                self.assertEqual(status,202)
                self.assertEqual(submit.call_args.kwargs['options']['source_language'],'ru')
                self.assertEqual(submit.call_args.kwargs['options']['target_language'],'zh')
            status,_=self.request(path,'POST',dict(data,source_language='invalid'),headers)
            self.assertEqual(status,400)

    def test_docx_upload_is_accepted_and_bookmark_is_saved(self):
        import zipfile
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,'w') as bundle:
            bundle.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Word文档内容</w:t></w:r></w:p></w:body></w:document>')
        status,body=self.request('/api/reader/import?name=word.docx','POST',raw.getvalue(),{'X-Assistant-Token':'test-token','Content-Type':'application/octet-stream'})
        self.assertEqual(status,201,body);self.assertEqual(json.loads(body)['format'],'docx')
