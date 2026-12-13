import importlib.util
import json
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine,AssistantError
from assistant.wake import WakeService

spec=importlib.util.spec_from_file_location('startup',Path(__file__).resolve().parents[1]/'scripts/setup-startup.py')
startup=importlib.util.module_from_spec(spec);spec.loader.exec_module(startup)


class WakeStartupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.config=load(self.root/'device/config.json');self.config['speak']=False
    def tearDown(self):self.temp.cleanup()
    def test_wake_phrase_and_command_keep_punctuation(self):
        engine=Engine(self.config)
        try:
            self.assertEqual(engine.wake.match('小荣，小荣，播放第二首。'),'播放第二首。')
            self.assertEqual(engine.wake.match('小龙小龙'), '')
            self.assertIsNone(engine.wake.match('声音很大'))
            self.assertEqual(engine.wake.match('小荣小荣九，十，十'),'九,十,十')
        finally:engine.close()
    def test_manual_task_interrupts_wake_before_execution(self):
        engine=Engine(self.config);started=threading.Event();recording=threading.Event();overlap=[]
        def record(folder,cancel,**kwargs):
            recording.set();started.set()
            try:
                cancel.wait(2)
                raise AssistantError('录音已取消')
            finally:recording.clear()
        def execute(task):
            overlap.append(recording.is_set());return 'done'
        try:
            with patch.object(engine,'record',side_effect=record),patch.object(engine,'execute',side_effect=execute):
                engine.wake.set_enabled(True)
                self.assertTrue(started.wait(2))
                task=engine.submit('test')
                end=time.monotonic()+3
                while engine.tasks[task['id']]['state'] not in ('succeeded','failed') and time.monotonic()<end:time.sleep(.02)
                self.assertEqual(engine.tasks[task['id']]['state'],'succeeded')
                self.assertEqual(overlap,[False])
                engine.wake.set_enabled(False)
                self.assertFalse(json.loads(Path(self.config['config_file']).read_text())['wake_enabled'])
        finally:engine.close()
    def test_wake_then_multi_turn_then_sleep(self):
        engine=Engine(self.config);ended=threading.Event();sent=[]
        samples=iter(['环境杂音','小荣小荣','你好','结束对话'])
        def record(folder,cancel,**kwargs):return next(samples,'')
        def execute(task):
            sent.append((task['text'],task['mode']))
            engine.active=task['text']!='结束对话'
            if not engine.active:ended.set()
            return 'done'
        try:
            with patch.object(engine,'record',side_effect=record),patch.object(engine,'execute',side_effect=execute),patch.object(engine,'speak') as speak:
                engine.wake.set_enabled(True)
                self.assertTrue(ended.wait(5))
                engine.wake.set_enabled(False)
                self.assertEqual(sent,[('你好','wake_text'),('结束对话','wake_text')])
                speak.assert_called_once()
                self.assertFalse(engine.active)
        finally:engine.close()

    def test_boot_and_shell_hooks_are_idempotent_and_removable(self):
        home=self.root/'home';home.mkdir();project=self.root/'my project';(project/'scripts').mkdir(parents=True)
        (project/'scripts/service.sh').write_text('#!/bin/bash\nexit 0\n')
        (home/'.bashrc').write_text('export EXISTING=1\n')
        (home/'.profile').write_text('export PROFILE=1\n')
        (home/'.termux/boot').mkdir(parents=True);(home/'.termux/boot/10-other').write_text('other')
        config=Path(self.config['config_file'])
        startup.install(project,config,home)
        startup.install(project,config,home)
        self.assertEqual((home/'.bashrc').read_text().count(startup.START),1)
        self.assertIn('export EXISTING=1',(home/'.bashrc').read_text())
        self.assertIn(str(home/'.profile'),(home/'.bash_profile').read_text())
        launcher=home/'.phone-assistant/autostart.sh'
        self.assertEqual(subprocess.run(['bash','-n',str(launcher)],capture_output=True).returncode,0)
        self.assertTrue(json.loads(config.read_text())['wake_enabled'])
        startup.install(project,config,home,disable=True)
        self.assertFalse(launcher.exists());self.assertNotIn(startup.START,(home/'.bashrc').read_text())
        self.assertEqual((home/'.termux/boot/10-other').read_text(),'other')
