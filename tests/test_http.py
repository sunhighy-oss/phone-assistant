import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from assistant.config import load
from assistant.core import Engine
from assistant.server import Server


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        config = load(Path(self.temp.name) / 'config.json')
        config['speak'] = False
        self.engine = Engine(config)
        try:
            self.server = Server(('127.0.0.1', 0), self.engine)
        except PermissionError as error:
            self.engine.close()
            self.temp.cleanup()
            self.skipTest('当前进程无监听端口权限：' + str(error))
        self.server.expected_host = '127.0.0.1:' + str(self.server.server_port)
        self.base = 'http://' + self.server.expected_host
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.engine.close()
        self.thread.join(); self.temp.cleanup()

    def request(self, path, data=None, headers=None):
        request = Request(self.base + path, data=json.dumps(data).encode() if data is not None else None,
                          headers=headers or {})
        return urlopen(request, timeout=3)

    def test_assets_health_and_authenticated_command(self):
        with self.request('/') as r:
            self.assertIn('小荣'.encode(), r.read())
        with self.request('/api/bootstrap') as r:
            token = json.load(r)['token']
        with self.request('/api/command', {'text': '清空对话'}, {
            'Content-Type': 'application/json', 'X-Assistant-Token': token}) as r:
            self.assertEqual(r.status, 202)
            self.assertNotIn('cancel', json.load(r))

    def test_cross_origin_write_and_bad_host_rejected(self):
        for headers, code in [({'Content-Type': 'application/json'}, 401),
                              ({'Origin': 'https://evil.example'}, 403),
                              ({'Host': 'evil.example'}, 403)]:
            with self.assertRaises(HTTPError) as ctx:
                self.request('/api/command', {'text': '拍照'}, headers)
            self.assertEqual(ctx.exception.code, code)
            ctx.exception.close()

    def test_file_traversal_and_unknown_tasks(self):
        for path in ['/api/files/../capture.jpg', '/api/tasks/missing', '/../../README.md']:
            with self.assertRaises(HTTPError) as ctx:
                self.request(path)
            self.assertEqual(ctx.exception.code, 404)
            ctx.exception.close()


if __name__ == '__main__':
    unittest.main()
