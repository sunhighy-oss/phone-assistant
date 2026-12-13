"""Segmented offline wake/listen service, sharing the engine's execution lock."""
import json
import re
import threading
import time
from pathlib import Path
from .media import compact,fold


class WakeService:
    def __init__(self, engine):
        self.engine=engine
        self.enabled=threading.Event()
        self.interrupt=threading.Event()
        self.thread=None
        self.lock=threading.RLock()
        self.info={'enabled':False,'phase':'disabled','last_text':'','error':''}

    def state(self):
        with self.lock:return dict(self.info)

    def update(self, **fields):
        with self.lock:self.info.update(fields)

    def set_enabled(self, enabled, persist=True):
        with self.lock:
            if enabled and self.engine.config.get('backend')!='termux':
                raise ValueError('当前唤醒采音仅支持 Termux 路线')
            if persist and self.engine.config.get('config_file'):
                path=Path(self.engine.config['config_file'])
                config=json.loads(path.read_text());config['wake_enabled']=enabled
                temp=path.with_name(path.name+'.wake-tmp')
                temp.write_text(json.dumps(config,ensure_ascii=False,indent=2));temp.chmod(0o600);temp.replace(path)
            self.engine.config['wake_enabled']=enabled
            self.update(enabled=enabled,error='')
            if enabled:
                self.enabled.set()
                if self.thread is None:
                    self.thread=threading.Thread(target=self.loop,daemon=True,name='wake-listener')
                    self.thread.start()
            else:
                self.enabled.clear();self.interrupt.set();self.update(phase='disabled')
        return self.state()

    def match(self, text):
        aliases=self.engine.config.get('wake_aliases',['小荣小荣','小龙小龙','笑容笑容'])
        for alias in aliases:
            if not isinstance(alias,str) or len(compact(alias))<4:continue
            pattern=r'^[\W_]*'+r'[\W_]*'.join(re.escape(c) for c in compact(alias))+r'[\W_]*'
            match=re.match(pattern,fold(text))
            if match:return fold(text)[match.end():].strip()
        return None

    def loop(self):
        engine=self.engine
        folder=Path(engine.config['data_dir'])/'wake-audio'
        folder.mkdir(exist_ok=True)
        while not engine.closed.is_set():
            if not self.enabled.wait(.3):continue
            # Check the queue and reset the cancellation event atomically with submit().
            # Otherwise a fast new cycle can erase a manual task's interrupt before enqueue.
            with engine.lock:
                busy=engine.current is not None or not engine.jobs.empty()
                if not busy:self.interrupt.clear()
            if busy:
                self.update(phase='busy')
                engine.closed.wait(.1)
                continue
            if time.monotonic()<getattr(engine,'reader_until',0):
                self.update(phase='reading_paused_listener')
                engine.closed.wait(.3)
                continue
            queued=None
            retry_delay=0
            if not engine.execution_lock.acquire(timeout=.2):
                self.update(phase='busy');engine.closed.wait(.05);continue
            try:
                if not self.enabled.is_set() or engine.closed.is_set():continue
                if engine.current is not None or not engine.jobs.empty():
                    self.update(phase='busy');engine.closed.wait(.05);continue
                # Never identify commands in the assistant's own music output.
                if engine.music.process is not None and engine.music.process.poll() is None:
                    with engine.music_lock:playing=engine.music.state()
                    if playing['path'] and not playing['paused']:
                        self.update(phase='music_paused_listener')
                        self.interrupt.wait(1);continue
                if engine.active and time.monotonic()-engine.last_activity>engine.config.get('session_timeout',600):
                    engine.active=False
                suffix='command' if engine.active else 'wake'
                self.update(phase='preparing_'+suffix)
                started=time.monotonic()
                text=engine.record(folder,self.interrupt,phase=lambda value:self.update(phase=value+'_'+suffix))
                self.update(last_cycle_s=round(time.monotonic()-started,3))
                if self.interrupt.is_set() or not self.enabled.is_set():continue
                self.update(last_text=text,error='')
                if engine.active:
                    queued=text
                else:
                    remainder=self.match(text)
                    if remainder is not None:
                        engine.active=True;engine.last_activity=time.monotonic()
                        self.update(phase='awakened')
                        if remainder:queued=remainder
                        else:engine.speak('我在，请稍等两秒再说出指令',self.interrupt)
            except Exception as error:
                if self.enabled.is_set() and not self.interrupt.is_set():
                    self.update(phase='error',error=str(error))
                    retry_delay=3
            finally:
                engine.execution_lock.release()
            if queued and self.enabled.is_set() and not self.interrupt.is_set():
                try:engine.submit(queued,'wake_text')
                except Exception as error:self.update(phase='error',error=str(error))
            self.interrupt.wait(retry_delay or .5)

    def close(self):
        self.enabled.clear();self.interrupt.set()
        if self.thread is not None:self.thread.join(timeout=12)
