import argparse
import base64
import binascii
import hmac
import json
import logging
import os
import secrets
import signal
import threading
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .config import load
from .core import AssistantError, Engine, run, TRANSLATION_LANGUAGES
from .imaging import capabilities
from .reading import MAX_FILE

WEB = Path(__file__).resolve().parent.parent / 'web'


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, engine):
        self.engine = engine
        self.token = secrets.token_urlsafe(32)
        self.expected_host = '127.0.0.1:' + str(address[1])
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        logging.info('%s %s', self.address_string(), fmt % args)

    def send(self, code, data, content_type='application/json; charset=utf-8'):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob: mediastream:; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def guard(self, write=False):
        if self.headers.get('Host') != self.server.expected_host:
            self.send(403, {'error': 'Host 不允许'})
            return False
        origin = self.headers.get('Origin')
        if origin and origin != 'http://' + self.server.expected_host:
            self.send(403, {'error': 'Origin 不允许'})
            return False
        if write and not hmac.compare_digest(self.headers.get('X-Assistant-Token', ''), self.server.token):
            self.send(401, {'error': '授权已失效，请刷新页面'})
            return False
        return True

    def do_GET(self):
        if not self.guard():
            return
        url = urlparse(self.path)
        engine = self.server.engine
        try:
            if url.path == '/api/health':
                self.send(200, {'ready': True, 'service': 'phone-assistant', 'version': '0.1.0'})
            elif url.path == '/api/bootstrap':
                self.send(200, {'token': self.server.token})
            elif url.path == '/api/capabilities':
                self.send(200,capabilities(engine.config,run))
            elif url.path == '/api/reader/books':
                self.send(200,{'books':engine.reading.books()})
            elif url.path == '/api/reader/text':
                params=parse_qs(url.query)
                self.send(200,engine.reading.page(params.get('id',[''])[0],int(params.get('start',['0'])[0]),int(params.get('limit',['20'])[0])))
            elif url.path == '/api/status':
                self.send(200, engine.status())
            elif url.path.startswith('/api/tasks/'):
                with engine.lock:
                    task = engine.tasks.get(url.path.split('/')[-1])
                    self.send(200 if task else 404, engine.public(task) if task else {'error': '任务不存在'})
            elif url.path == '/api/music/library':
                params = parse_qs(url.query)
                query = params.get('query', [''])[0][:200]
                filters = {k:params[k][0][:200] for k in ('artist','album','genre','year','format') if k in params}
                items = engine.music.library(query, filters)
                self.send(200, {'total': len(items), 'items': [{k:v for k,v in item.items() if k not in ('body','terms','lyrics','mtime','size')} for item in items[:10]]})
            elif url.path == '/api/music/info':
                self.send(200,engine.music.catalog.info())
            elif url.path == '/api/music/queue':
                # Route state reads through the same music lock as writes.
                if not engine.music_lock.acquire(blocking=False):
                    self.send(409, {'error': '任务正在使用播放器，请稍后刷新'})
                else:
                    try:
                        self.send(200, engine.music.state())
                    finally:
                        engine.music_lock.release()
            elif url.path.startswith('/api/files/'):
                parts = url.path.split('/')
                if len(parts) != 5 or len(parts[3]) != 32 or any(c not in '0123456789abcdef' for c in parts[3]) or parts[4] != 'capture.jpg':
                    self.send(404, {'error': '文件不存在'})
                else:
                    image = Path(engine.config['data_dir']) / parts[3] / 'capture.jpg'
                    self.send(200, image.read_bytes(), 'image/jpeg')
            else:
                files = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8')}
                if url.path not in files:
                    self.send(404, {'error': '不存在'})
                    return
                filename, kind = files[url.path]
                self.send(200, (WEB / filename).read_bytes(), kind)
        except ValueError as error:
            self.send(400,{"error":str(error)})
        except FileNotFoundError:
            self.send(404, {'error': '文件不存在'})
        except Exception as error:
            self.send(503, {'error': str(error)})

    def do_POST(self):
        if not self.guard(write=True):
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            url=urlparse(self.path)
            if url.path=='/api/reader/import':
                if size<1 or size>MAX_FILE or self.headers.get('Content-Type')!='application/octet-stream':raise ValueError('文件须小于32MB')
                name=parse_qs(url.query).get('name',[''])[0]
                with tempfile.NamedTemporaryFile(dir=self.server.engine.config['data_dir'],suffix='.reading-upload') as output:
                    remaining=size
                    while remaining:
                        chunk=self.rfile.read(min(65536,remaining))
                        if not chunk:raise ValueError('文件传输中断')
                        output.write(chunk);remaining-=len(chunk)
                    output.flush()
                    self.send(201,self.server.engine.reading.import_file(output.name,name))
                return
            upload = url.path == '/api/camera/upload'
            if size < 1 or size > (8 * 1024 * 1024 if upload else 16384) or not self.headers.get('Content-Type', '').startswith('application/json'):
                self.send(400, {'error': '请求类型或大小无效（普通请求16KB，照片8MB）'})
                return
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError('JSON 必须是对象')
            engine = self.server.engine
            path = urlparse(self.path).path
            if path=='/api/reader/progress':
                self.send(200,engine.reading.progress(data.get('id',''),data.get('position'),data.get('offset',0),data.get('style','normal')))
            elif path=='/api/reader/session':
                active=data.get('active')
                if type(active) is not bool:raise ValueError('active必须为布尔值')
                if active and (engine.current is not None or not engine.jobs.empty()):raise ValueError('助手正在处理任务，请稍后朗读')
                if active and engine.music.process is not None and engine.music.process.poll() is None:
                    if not engine.music_lock.acquire(blocking=False):raise ValueError('播放器正忙，请稍后朗读')
                    try:
                        state=engine.music.state()
                        if state.get('path') and not state.get('paused'):engine.music.control('pause')
                    finally:engine.music_lock.release()
                engine.reader_until=time.monotonic()+20 if active else 0
                if active:engine.wake.interrupt.set()
                self.send(200,{'active':active})
            elif path == '/api/command':
                text, mode = data.get('text', ''), data.get('mode', 'text')
                if mode not in ('text','voice','voice_music'):raise ValueError('指令输入模式无效')
                if not isinstance(text, str) or len(text) > 4000:
                    raise ValueError('指令过长或类型错误')
                self.send(202, engine.submit(text, mode))
            elif path in ('/api/camera/action','/api/camera/upload'):
                action=data.get('action','photo')
                if action not in ('photo','ocr','translate','describe'):raise ValueError('图像操作无效')
                source=data.get('source_image')
                if source is not None and (not isinstance(source,str) or len(source)!=32 or any(c not in '0123456789abcdef' for c in source)):
                    raise ValueError('照片来源无效')
                camera=data.get('camera_id','auto')
                if not isinstance(camera,str) or len(camera)>20:raise ValueError('摄像头编号无效')
                source_language=data.get('source_language','auto')
                if source_language!='auto' and source_language not in TRANSLATION_LANGUAGES:raise ValueError('原文语言无效')
                target=data.get('target_language','auto')
                if (target != 'auto' and target not in TRANSLATION_LANGUAGES):raise ValueError('目标语言无效')
                rotation=data.get('rotation',0);psm=data.get('psm',3)
                if type(rotation) is not int or rotation not in (0,90,180,270) or type(psm) is not int or psm not in (3,6,11):raise ValueError('图像参数无效')
                options={'source_language':source_language,'action':action,'source_image':source,'camera_id':camera,'target_language':target,'rotation':rotation,'psm':psm}
                labels={'photo':'拍照','ocr':'拍照读字','translate':'拍照翻译','describe':'图片辨物'}
                image_bytes=None
                if upload:
                    if source is not None:raise ValueError('上传不能同时指定原照片')
                    try:image_bytes=base64.b64decode(data.get('image',''),validate=True)
                    except (ValueError,TypeError,binascii.Error):raise ValueError('照片编码无效')
                    if not image_bytes or len(image_bytes)>6*1024*1024 or not image_bytes.startswith(b'\xff\xd8\xff'):
                        raise ValueError('请选择小于6MB的JPEG照片')
                self.send(202,engine.submit(labels[action],'camera',options=options,image_bytes=image_bytes))
            elif path == '/api/translate':
                text=data.get('text','');target=data.get('target_language','auto');source_language=data.get('source_language','auto')
                if source_language!='auto' and source_language not in TRANSLATION_LANGUAGES:raise ValueError('原文语言无效')
                if not isinstance(text,str) or not text.strip() or len(text)>4000 or (target != 'auto' and target not in TRANSLATION_LANGUAGES):raise ValueError('翻译参数无效或原文为空')
                self.send(202,engine.submit(text,'translate_text',options={'target_language':target,'source_language':source_language}))
            elif path == '/api/music/retry':
                source=data.get('source','')
                if not isinstance(source,str) or not source.isalnum():
                    raise ValueError('语音任务无效')
                self.send(202,engine.submit(source,'music_retry'))
            elif path == '/api/music/search':
                query = data.get('query','')
                filters = data.get('filters',{})
                if not isinstance(query,str) or len(query)>200 or not isinstance(filters,dict):
                    raise ValueError('查询参数无效')
                if any(k not in ('artist','album','genre','year','format') or not isinstance(v,str) or len(v)>200 for k,v in filters.items()):
                    raise ValueError('筛选参数无效')
                self.send(202, engine.submit(query,'library',filters))
            elif path == '/api/music/select':
                source, choice = data.get('source',''), str(data.get('choice',''))
                if not isinstance(source,str) or not source.isalnum() or (choice!='all' and not choice.isdigit()):
                    raise ValueError('选择参数无效')
                self.send(202, engine.submit('@music-select '+source+' '+choice))
            elif path == '/api/music/alias':
                source, track, aliases = data.get('source',''),data.get('track_id',''),data.get('aliases','')
                if not isinstance(source,str) or not isinstance(track,str) or not source.isalnum() or not track.isalnum() or not isinstance(aliases,str) or len(aliases)>1000:
                    raise ValueError('别名参数无效')
                self.send(202,engine.submit('@music-alias '+source+' '+track+' '+aliases))
            elif path == '/api/music/scan':
                self.send(202,engine.submit('更新音乐库'))
            elif path == '/api/wake':
                enabled=data.get('enabled')
                if not isinstance(enabled,bool):raise ValueError('enabled 必须为布尔值')
                self.send(200,engine.wake.set_enabled(enabled))
            elif path == '/api/cancel':
                self.send(200, engine.cancel(data.get('task_id', '')))
            elif path == '/api/shutdown':
                self.send(202, {'state': 'stopping'})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                self.send(404, {'error': '不存在'})
        except (ValueError, TypeError, AssistantError) as error:
            self.send(400, {'error': str(error)})
        except Exception:
            logging.exception('Request failed')
            self.send(500, {'error': '后台异常，请查看日志'})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default=str(Path.home() / '.phone-assistant/config.json'))
    args = parser.parse_args()
    config = load(args.config)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    engine = Engine(config)
    server = Server(('127.0.0.1', int(config['port'])), engine)
    pid = Path(config['data_dir']) / 'server.pid'
    pid.write_text(str(os.getpid()))
    os.chmod(str(pid), 0o600)
    def stop(signum, frame):
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        logging.info('Open http://%s', server.expected_host)
        if config.get('wake_enabled',False):engine.wake.set_enabled(True,persist=False)
        server.serve_forever(poll_interval=.2)
    finally:
        engine.close()
        server.server_close()
        pid.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
