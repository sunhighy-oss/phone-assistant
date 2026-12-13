import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from assistant.config import load
from assistant.core import Engine,route
from assistant.vision import VisionRuntime


class VisionTests(unittest.TestCase):
    def test_voice_object_identification(self):
        self.assertEqual(route('请拍照辨物'),('describe',''))
        self.assertEqual(route('识别这个物品'),('describe',''))

    def test_missing_model_is_actionable_and_external_server_is_not_killed(self):
        runtime=VisionRuntime({'vision_url':'http://127.0.0.1:8082'})
        with patch.object(runtime,'healthy',return_value=False):
            with self.assertRaisesRegex(ValueError,'install-vision'):runtime.ensure(threading.Event())
        with patch.object(runtime,'healthy',return_value=True),patch('assistant.vision.subprocess.Popen') as popen:
            runtime.ensure(threading.Event());runtime.release();popen.assert_not_called()
    def test_owned_visual_process_is_reaped(self):
        runtime=VisionRuntime({});process=Mock();process.poll.return_value=None;runtime.process=process
        runtime.release();process.terminate.assert_called_once();process.wait.assert_called_once();self.assertIsNone(runtime.process)
    def test_object_name_and_introduction_are_requested_translated_and_spoken(self):
        with tempfile.TemporaryDirectory() as folder:
            config=load(Path(folder)/'config.json');config['speak']=True;engine=Engine(config)
            source='a'*32;photo=Path(config['data_dir'])/source;photo.mkdir();(photo/'capture.jpg').write_bytes(b'photo')
            task={'id':'identify','mode':'camera','text':'拍照辨物','cancel':threading.Event(),'options':{'action':'describe','source_image':source}}
            try:
                with patch('assistant.core.run',side_effect=lambda args,**kwargs:Path(args[-1]).write_bytes(b'resized jpeg')),patch.object(engine,'llm',return_value='Name: mug. Introduction: A handled cup for drinks.') as model,patch.object(engine,'translate',return_value='名称：马克杯。简介：带把手的饮水杯。') as translate,patch.object(engine,'speak') as speak,patch.object(engine.vision,'release') as release:
                    result=engine.execute(task)
                    self.assertIn('马克杯',result);self.assertIn('Name:',model.call_args.args[0][0]['content'][0]['text'])
                    self.assertTrue(model.call_args.kwargs['vision']);release.assert_called_once();translate.assert_called_once();speak.assert_called_once();self.assertIn('vision_s',task['timings'])
            finally:engine.close()

    def test_vision_input_budget_is_used_only_when_binary_supports_it(self):
        from types import SimpleNamespace
        runtime=VisionRuntime({'threads':4})
        with patch('assistant.vision.subprocess.run',return_value=SimpleNamespace(stdout='--image-max-tokens --no-mmproj-offload',stderr='')):
            args=runtime.command(Path('/binary'),Path('/model'),Path('/projector'))
        self.assertEqual(args[args.index('--image-max-tokens')+1],'256')
        self.assertIn('--no-mmproj-offload',args)
        with patch('assistant.vision.subprocess.run',return_value=SimpleNamespace(stdout='--mmproj',stderr='')):
            self.assertNotIn('--image-max-tokens',runtime.command(Path('/binary'),Path('/model'),Path('/projector')))

    def test_vision_transport_timeout_and_output_budget_are_independent_of_chat(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            config=load(Path(folder)/'config.json');engine=Engine(config);calls=[]
            def request(args,**kwargs):
                calls.append((args,kwargs,json.loads(Path(args[-2]).read_text())))
                return json.dumps({'choices':[{'message':{'content':'Name: cup'}}]})
            try:
                with patch.object(engine.vision,'ensure'),patch.object(engine,'ensure_llm'),patch('assistant.core.run',side_effect=request):
                    engine.llm([],threading.Event(),vision=True)
                    engine.llm([],threading.Event())
                self.assertEqual(calls[0][0][-1],'600');self.assertEqual(calls[0][1]['timeout'],615)
                self.assertEqual(calls[0][2]['max_tokens'],80)
                self.assertEqual(calls[1][0][-1],'180');self.assertEqual(calls[1][2]['max_tokens'],160)
            finally:engine.close()

    def test_recognition_uses_smaller_image_and_preserves_original(self):
        import base64,json,shutil,subprocess
        if not shutil.which('ffmpeg'):self.skipTest('ffmpeg unavailable')
        with tempfile.TemporaryDirectory() as folder:
            config=load(Path(folder)/'config.json');config['speak']=False;engine=Engine(config)
            source='b'*32;original=Path(config['data_dir'])/source;original.mkdir()
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=green:s=1600x900','-frames:v','1',str(original/'capture.jpg')],check=True)
            raw=(original/'capture.jpg').read_bytes()
            task={'id':'small-image','mode':'camera','text':'辨物','cancel':threading.Event(),'options':{'action':'describe','source_image':source}}
            try:
                with patch.object(engine,'llm',return_value='名称：杯子。简介：用于饮水。') as model:
                    engine.execute(task)
                work=Path(config['data_dir'])/'small-image'
                self.assertEqual((work/'capture.jpg').read_bytes(),raw)
                probe=subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=width,height','-of','json',str(work/'vision-input.jpg')])
                dimensions=json.loads(probe)['streams'][0]
                self.assertLessEqual(max(dimensions['width'],dimensions['height']),512)
                encoded=model.call_args.args[0][0]['content'][1]['image_url']['url'].split(',')[1]
                self.assertEqual(base64.b64decode(encoded),(work/'vision-input.jpg').read_bytes())
                self.assertEqual(task['vision_settings']['timeout_s'],600)
            finally:engine.close()
