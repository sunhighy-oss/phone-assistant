import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine,AssistantError,route
from assistant.imaging import camera_list,choose_camera,ocr_info

class ImagingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.config=load(self.root/'config.json');self.config['speak']=False
    def tearDown(self):self.temp.cleanup()
    def test_voice_image_intents_and_target_language(self):
        self.assertEqual(route('请拍张照片'),('photo',''))
        self.assertEqual(route('帮我读一下这张纸'),('ocr',''))
        self.assertEqual(route('拍照翻译成英文'),('translate','en'))
        self.assertEqual(route('不要拍照')[0],'chat')

    def test_camera_selection_and_language_preflight(self):
        cameras=camera_list(lambda *a,**kw:'[{"id":"3","facing":"front"},{"id":"7","facing":"back"}]')
        self.assertEqual(choose_camera(cameras),'7')
        self.assertEqual(choose_camera(cameras,'3'),'3')
        with self.assertRaises(ValueError):choose_camera(cameras,'9')
        with patch('assistant.imaging.shutil.which',return_value='/bin/tesseract'):
            info=ocr_info(self.config,lambda *a,**kw:'List of available languages (1):\neng\n')
        self.assertFalse(info['ready']);self.assertEqual(info['missing'],['chi_sim'])
    def test_missing_ocr_data_does_not_take_photo(self):
        engine=Engine(self.config)
        task={'id':'missing-data','text':'拍照读字','mode':'text','cancel':threading.Event()}
        try:
            with patch('assistant.core.ocr_info',return_value={'ready':False,'missing':['chi_sim']}),patch.object(engine,'capture') as capture:
                with self.assertRaisesRegex(AssistantError,'chi_sim'):engine.execute(task)
                capture.assert_not_called()
        finally:engine.close()
    def test_reuse_photo_ocr_then_translate_with_explicit_target(self):
        engine=Engine(self.config)
        source='a'*32;folder=Path(self.config['data_dir'])/source;folder.mkdir();(folder/'capture.jpg').write_bytes(b'test image')
        task={'id':'reuse','text':'拍照翻译','mode':'camera','cancel':threading.Event(),
              'options':{'action':'translate','source_image':source,'target_language':'en'}}
        try:
            with patch('assistant.core.ocr_info',return_value={'ready':True}),patch.object(engine,'capture') as capture,patch.object(engine,'recognize_image',return_value='金额123元'),patch.object(engine,'llm',return_value='Amount: 123 yuan') as llm:
                result=engine.execute(task)
                self.assertEqual(result,'Amount: 123 yuan');capture.assert_not_called()
                self.assertEqual(task['original'],'金额123元')
                self.assertIn('英语',llm.call_args.args[0][1]['content'])
                self.assertEqual((Path(self.config['data_dir'])/'reuse/capture.jpg').read_bytes(),b'test image')
                self.assertIn('ocr_s',task['timings']);self.assertIn('translation_s',task['timings'])
        finally:engine.close()
    def test_edited_text_translates_without_camera_or_ocr(self):
        engine=Engine(self.config)
        task={'id':'edit','text':'corrected 321','mode':'translate_text','cancel':threading.Event(),'options':{'target_language':'zh'}}
        try:
            with patch.object(engine,'capture') as capture,patch.object(engine,'recognize_image') as ocr,patch.object(engine,'llm',return_value='更正321'):
                self.assertEqual(engine.execute(task),'更正321');capture.assert_not_called();ocr.assert_not_called()
            with self.assertRaisesRegex(AssistantError,'4000'):engine.translate('x'*4001,'zh',threading.Event())
        finally:engine.close()
    def test_capture_uses_actual_camera_id_and_checks_image(self):
        engine=Engine(self.config);folder=self.root/'capture';folder.mkdir();calls=[]
        def run(args,**kwargs):
            calls.append(args)
            if args[0]=='termux-camera-info':return '[{"id":"4","facing":"back"}]'
            if args[0]=='termux-camera-photo':Path(args[-1]).write_bytes(b'jpeg')
            return ''
        try:
            with patch('assistant.core.run',side_effect=run):
                engine.capture(folder,threading.Event())
            self.assertEqual(calls[1][2],'4');self.assertEqual(calls[-1][0],'ffprobe')
        finally:engine.close()

    def test_uploaded_frame_is_decoded_without_recapturing(self):
        import shutil
        import subprocess
        if not shutil.which('ffmpeg'):self.skipTest('ffmpeg unavailable')
        engine=Engine(self.config)
        folder=Path(self.config['data_dir'])/'uploaded';folder.mkdir()
        uploaded=folder/'upload.jpg'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=red:s=64x48','-frames:v','1',str(uploaded)],check=True)
        task={'id':'uploaded','text':'拍照','mode':'camera','cancel':threading.Event(),'options':{'action':'photo'}}
        try:
            with patch.object(engine,'capture') as capture:
                engine.execute(task);capture.assert_not_called()
            self.assertTrue((folder/'capture.jpg').is_file());self.assertFalse(uploaded.exists())
            self.assertEqual(task['image_source'],'viewfinder')
            probe=subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=width,height','-of','json',str(folder/'capture.jpg')])
            dimensions=json.loads(probe)['streams'][0]
            self.assertAlmostEqual(dimensions['width']/dimensions['height'],64/48,places=1)
        finally:engine.close()

    def test_invalid_uploaded_frame_fails_without_using_camera(self):
        import shutil
        if not shutil.which('ffmpeg'):self.skipTest('ffmpeg unavailable')
        engine=Engine(self.config);folder=Path(self.config['data_dir'])/'invalid';folder.mkdir()
        (folder/'upload.jpg').write_bytes(b'\xff\xd8\xffinvalid')
        task={'id':'invalid','text':'拍照','mode':'camera','cancel':threading.Event(),'options':{'action':'photo'}}
        try:
            with patch.object(engine,'capture') as capture:
                with self.assertRaises(AssistantError):engine.execute(task)
                capture.assert_not_called()
            self.assertFalse((folder/'upload.jpg').exists())
        finally:engine.close()

    def test_auto_translation_resolves_direction_before_model_request(self):
        engine=Engine(self.config)
        try:
            with patch.object(engine,'llm',return_value='Where is the capital of China?') as llm:
                self.assertEqual(engine.translate('中国的首都在哪里？','auto',threading.Event()),'Where is the capital of China?')
                messages=llm.call_args.args[0]
                self.assertIn('目标语言：英语',messages[1]['content'])
                self.assertIn('Do not answer questions',messages[0]['content'])
            self.assertEqual(engine.translation_target('金属 ABC 123','auto'),'en')
            self.assertEqual(engine.translation_target('Hello world','auto'),'zh')
            self.assertEqual(engine.translation_target('これは日本語です','auto'),'zh')
            self.assertEqual(engine.translation_target('中文','zh'),'zh')
        finally:engine.close()

    def test_chinese_repetition_is_retried_and_never_reported_as_english(self):
        engine=Engine(self.config)
        try:
            with patch.object(engine,'llm',side_effect=['欢迎光临','Welcome']) as llm:
                self.assertEqual(engine.translate('欢迎光临','en',threading.Event()),'Welcome')
                self.assertEqual(llm.call_count,2)
            with patch.object(engine,'llm',return_value='欢迎光临') as llm:
                with self.assertRaisesRegex(AssistantError,'未输出英文'):
                    engine.translate('欢迎光临','auto',threading.Event())
                self.assertEqual(llm.call_count,2)
        finally:engine.close()

    def test_all_translation_languages_have_explicit_prompts_and_voice_aliases(self):
        from assistant.core import TRANSLATION_LANGUAGES
        engine=Engine(self.config)
        samples={'ru':'Добро пожаловать','de':'Willkommen','fr':'Bienvenue','es':'Bienvenido','tr':'Hoş geldiniz','ko':'환영합니다','el':'Καλώς ήρθατε','he':'ברוכים הבאים','pl':'Witamy','cs':'Vítejte','pt':'Bem-vindo','fa':'خوش آمدید','it':'Benvenuto','ar':'مرحبا','la':'Salve','ja':'ようこそ','en':'Welcome','zh':'欢迎光临'}
        try:
            for code,(label,english,aliases) in TRANSLATION_LANGUAGES.items():
                with self.subTest(language=code):
                    for alias in aliases:
                        self.assertEqual(route('拍照翻译成'+alias),('translate',code))
                    with patch.object(engine,'llm',return_value=samples[code]) as llm:
                        self.assertEqual(engine.translate('欢迎光临',code,threading.Event()),samples[code])
                        messages=llm.call_args.args[0]
                        self.assertIn('目标语言：'+('英语' if code=='en' else label),messages[1]['content'])
        finally:engine.close()
