"""On-demand local multimodal server; never stops an externally owned process."""
import subprocess
import threading
import time
from pathlib import Path
from urllib.request import urlopen


class VisionRuntime:
    def __init__(self,config):self.config=config;self.process=None;self.lock=threading.RLock()
    def healthy(self):
        try:
            with urlopen(self.config.get('vision_url','http://127.0.0.1:8082').rstrip('/')+'/health',timeout=1) as response:return response.status==200
        except Exception:return False
    def command(self,binary,model,projector):
        limit=int(self.config.get('vision_image_max_tokens',256))
        if not 64<=limit<=1024:raise ValueError('vision_image_max_tokens须在64到1024之间')
        command=[str(binary),'-m',str(model),'--mmproj',str(projector),'--alias',self.config.get('vision_model','local-vision'),'--host','127.0.0.1','--port','8082','-t',str(self.config.get('threads',4)),'-c','2048','-np','1','-ngl','0']
        help_result=subprocess.run([str(binary),'--help'],capture_output=True,text=True,timeout=20)
        help_text=help_result.stdout+help_result.stderr
        if '--image-max-tokens' in help_text:command.extend(['--image-max-tokens',str(limit)])
        if '--no-mmproj-offload' in help_text:command.append('--no-mmproj-offload')
        return command

    def ensure(self,cancel):
        if self.healthy():return
        if self.config.get('vision_url','http://127.0.0.1:8082')!='http://127.0.0.1:8082':raise ValueError('配置的视觉服务不可用')
        binary=Path(self.config.get('vision_bin') or self.config.get('llama_bin',''))
        model=Path(self.config.get('vision_model_file',''));projector=Path(self.config.get('vision_mmproj',''))
        if not all(path.is_file() for path in (binary,model,projector)):raise ValueError('辨物视觉模型未部署，请运行 scripts/install-vision.py --config 当前配置路径')
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                with (Path(self.config['data_dir'])/'vision.log').open('ab') as log:
                    self.process=subprocess.Popen(self.command(binary,model,projector),stdout=log,stderr=log)
        end=time.monotonic()+180
        while time.monotonic()<end:
            if cancel.wait(.25):self.release();raise ValueError('任务已取消')
            if self.process is None or self.process.poll() is not None:raise ValueError('视觉模型启动失败，请查看 data/vision.log；llama-server需要支持 --mmproj')
            if self.healthy():return
        self.release();raise ValueError('视觉模型加载超时，请查看 data/vision.log')
    def release(self):
        with self.lock:
            process=self.process;self.process=None
            if process is not None and process.poll() is None:
                process.terminate()
                try:process.wait(5)
                except subprocess.TimeoutExpired:process.kill();process.wait()
