import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from assistant.config import load
from assistant.core import AssistantError, Engine, Music, PropertyUnavailable, normalize, route, run


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = load(Path(self.temp.name) / 'config.json')
        self.config.update(speak=False, music_dir=self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_negation_never_triggers_camera(self):
        for text in ['不要拍照', '不想听下一首', '请解释暂停的意思']:
            self.assertEqual(route(text)[0], 'chat')
        self.assertEqual(route('拍照'), ('photo', ''))
        self.assertEqual(route('播放 月光奏鸣曲'), ('play', '月光奏鸣曲'))

    def test_library_unicode_extensions_and_exact_priority(self):
        for name in ['月光.MP3', '月光 第一乐章.m4a', '别的曲子.flac', '月光.txt']:
            (Path(self.temp.name) / name).write_text('sample')
        matches = Music(self.config).library('月光')
        self.assertEqual(len(matches), 2)
        self.assertEqual(matches[0]['title'], '月光')
        self.assertEqual(normalize('ＡＢＣ 123！'), 'abc123')

    def test_empty_search_does_not_interrupt_player(self):
        music = Music(self.config)
        with patch.object(music, 'ipc') as ipc:
            with self.assertRaises(AssistantError):
                music.play('不存在')
            ipc.assert_not_called()

    def test_idle_player_does_not_block_voice_input(self):
        engine = Engine(self.config)
        fake = unittest.mock.Mock()
        fake.poll.return_value = None
        engine.music.process = fake
        def ipc(command):
            if command == ['get_property', 'path']:
                raise PropertyUnavailable('播放器：property unavailable')
            return {'pause': False, 'playlist': []}[command[1]]
        task = {'id': 'idle-voice', 'mode': 'voice', 'text': '', 'cancel': threading.Event()}
        try:
            with patch.object(engine.music, 'ipc', side_effect=ipc), patch.object(engine, 'record', return_value='小荣小荣') as record:
                self.assertEqual(engine.execute(task), '我在，请说出指令')
                record.assert_called_once()
            with patch.object(engine.music, 'ipc', side_effect=AssistantError('播放器断线')):
                with self.assertRaisesRegex(AssistantError, '播放器断线'):
                    engine.music.state()
        finally:
            engine.music.process = None
            engine.close()

    def test_other_player_property_failure_does_not_block_recording(self):
        engine = Engine(self.config)
        fake = unittest.mock.Mock()
        fake.poll.return_value = None
        engine.music.process = fake
        task = {'id': 'voice-preflight', 'mode': 'voice', 'text': '', 'cancel': threading.Event()}
        try:
            with patch.object(engine.music, 'state', side_effect=AssistantError('播放器：property unavailable')), patch.object(engine, 'record', return_value='小荣小荣') as record:
                self.assertEqual(engine.execute(task), '我在，请说出指令')
                record.assert_called_once()
                self.assertIn('property unavailable', task['warning'])
        finally:
            engine.music.process = None
            engine.close()

    def test_persistent_asr_reuses_server_without_loading_cli(self):
        self.config['asr_mode'] = 'server'
        engine = Engine(self.config)
        try:
            with patch('assistant.core.run', return_value='{"text":"你好，中国的首都在哪里"}') as command:
                text = engine.transcribe(Path(self.temp.name)/'input.wav', Path(self.temp.name), threading.Event())
                self.assertEqual(text, '你好，中国的首都在哪里')
                self.assertEqual(command.call_args.args[0][0], 'curl')
                self.assertIn('http://127.0.0.1:8083/inference', command.call_args.args[0])
            with patch('assistant.core.run', return_value='{"text":""}'):
                with self.assertRaisesRegex(AssistantError, '未识别'):
                    engine.transcribe(Path('input.wav'), Path(self.temp.name), threading.Event())
        finally:
            engine.close()

    def test_audio_context_is_opt_in_and_long_audio_falls_back(self):
        import wave
        folder = Path(self.temp.name)
        wav = folder / 'ctx.wav'
        self.config['asr_audio_ctx'] = 768
        engine = Engine(self.config)
        try:
            for seconds, expected in [(6, '768'), (20, '0')]:
                with wave.open(str(wav), 'wb') as stream:
                    stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(16000)
                    stream.writeframes(b'\0\0' * (16000 * seconds))
                def invoke(args, **kwargs):
                    (folder / 'transcript.txt').write_text('中国的首都在哪里')
                    self.assertEqual(args[args.index('-ac') + 1], expected)
                    return ''
                with patch('assistant.core.run', side_effect=invoke):
                    self.assertEqual(engine.transcribe(wav, folder, threading.Event()), '中国的首都在哪里')
        finally:
            engine.close()

    def test_cancel_subprocess_reaps_child(self):
        import sys
        cancel = threading.Event()
        timer = threading.Timer(.1, cancel.set)
        timer.start()
        start = time.monotonic()
        with self.assertRaises(AssistantError):
            run([sys.executable, '-c', 'import time;time.sleep(20)'], cancel=cancel)
        self.assertLess(time.monotonic() - start, 3)
        timer.join()

    def test_tasks_cancel_and_session_timeout(self):
        engine = Engine(self.config)
        try:
            task = engine.submit('小荣小荣')
            end = time.monotonic() + 2
            while engine.tasks[task['id']]['state'] not in ('succeeded', 'failed') and time.monotonic() < end:
                time.sleep(.02)
            self.assertEqual(engine.tasks[task['id']]['state'], 'succeeded')
            self.assertEqual(engine.tasks[task['id']]['tts_status'], 'disabled')
            self.assertNotIn('tts_s', engine.tasks[task['id']]['timings'])
            self.assertTrue(engine.status()['session_active'])
            engine.last_activity = time.monotonic() - 601
            self.assertFalse(engine.status()['session_active'])
            with patch.object(engine, 'execute', side_effect=AssistantError('后端不可用')):
                task = engine.submit('你好')
                end = time.monotonic() + 2
                while engine.tasks[task['id']]['state'] not in ('failed', 'succeeded') and time.monotonic() < end:
                    time.sleep(.02)
                self.assertEqual(engine.tasks[task['id']]['state'], 'failed')
                self.assertIn('后端不可用', engine.tasks[task['id']]['error'])
        finally:
            engine.close()

    def test_pause_not_resumed_after_command(self):
        engine = Engine(self.config)
        task = {'id': 'test', 'mode': 'text', 'text': '暂停', 'cancel': threading.Event()}
        try:
            fake = unittest.mock.Mock()
            fake.poll.return_value = None
            engine.music.process = fake
            with patch.object(engine.music, 'state', return_value={'path': 'a', 'paused': False}), patch.object(engine.music, 'control') as control:
                engine.execute(task)
                self.assertEqual([c.args[0] for c in control.call_args_list], ['pause', 'pause'])
        finally:
            engine.music.process = None
            engine.close()


if __name__ == '__main__':
    unittest.main()
