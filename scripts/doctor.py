#!/usr/bin/env python3
"""Non-mutating environment diagnostics; no recording or camera capture."""
import argparse
import json
import shutil
import sys
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('--config', default=str(Path.home() / '.phone-assistant/config.json'))
args = parser.parse_args()
path = Path(args.config).expanduser()
if not path.is_file():
    raise SystemExit('尚无配置，请运行 install.sh 或首次启动后台')
config = json.loads(path.read_text())
checks = []
for key in ('llama_bin', 'whisper_bin', 'llama_model', 'whisper_model'):
    target = Path(config[key]).expanduser()
    checks.append((key, target.is_file() and target.stat().st_size > 0, str(target)))
for command in ['ffmpeg', 'ffprobe', 'mpv', 'tesseract'] + (['termux-microphone-record', 'termux-camera-photo', 'termux-tts-speak'] if config['backend']=='termux' else []):
    checks.append((command, bool(shutil.which(command)), shutil.which(command) or '未安装'))
for name, ok, detail in checks:
    print(('OK   ' if ok else 'MISS ') + name + '  ' + detail)
print('回答播报开关：' + ('开启' if config.get('speak',True) else '关闭（speak=false）'))
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from assistant.imaging import ocr_info
config['data_dir']=str(path.parent/'data')
def probe(args,timeout=10,cancel=None):
    result=subprocess.run([str(a) for a in args],capture_output=True,check=True,timeout=timeout)
    return result.stdout.decode('utf-8','replace')
ocr=ocr_info(config,probe)
print('OCR 数据：'+json.dumps(ocr,ensure_ascii=False))
print('相机权限、音频输出、视觉模型和实际识别质量仍需手机实测。')
if config['backend'] != 'termux':
    print('Linux Deploy 当前支持文字/模型/音乐；Android 硬件桥接尚待实现。')
sys.exit(0 if all(ok for _,ok,_ in checks) else 1)
