#!/usr/bin/env python3
"""Download vision models on the computer, verify SHA256, install over USB offline."""
import argparse
import datetime
import importlib.util
import json
import shlex
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('vision_installer',ROOT/'scripts/install-vision.py')
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)
spec=importlib.util.spec_from_file_location('adb_device',ROOT/'scripts/adb-device.py')
device=importlib.util.module_from_spec(spec);spec.loader.exec_module(device)
REPOSITORY='/ggml-org/SmolVLM-500M-Instruct-GGUF/resolve/72e986006ef53e37cdd3f6d4241c90b0f01df376/'


def cached_download(endpoint,directory,offline=False):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    for name,digest,_ in installer.ARTIFACTS:
        target=directory/name
        if target.is_file() and installer.checksum(target)==digest:print('复用已校验模型：'+name,flush=True);continue
        if offline:raise ValueError('离线模型缺失或校验失败：'+str(target))
        partial=target.with_name(target.name+'.part')
        if partial.is_file() and installer.checksum(partial)==digest:partial.replace(target);continue
        print('Mac下载：'+name+'（支持断点续传）',flush=True)
        subprocess.run(['curl','--fail','--location','--retry','3','--retry-delay','2','--connect-timeout','20','--max-time','3600','--continue-at','-','--output',str(partial),endpoint.rstrip('/')+REPOSITORY+name],check=True)
        if installer.checksum(partial)!=digest:
            partial.unlink();raise ValueError('模型SHA256不匹配：'+name)
        partial.replace(target)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--device-project',default='/data/data/com.termux/files/home/phone-assistant')
    parser.add_argument('--device-config',default='/data/data/com.termux/files/home/.phone-assistant/config.json')
    parser.add_argument('--model-dir',default=str(ROOT/'dist/vision-models'))
    parser.add_argument('--endpoint',default='https://huggingface.co',help='模型下载HTTPS站点，校验和保持不变')
    parser.add_argument('--offline',action='store_true',help='只使用已下载并通过校验的模型')
    args=parser.parse_args()
    args.model_dir=str(Path(args.model_dir).expanduser().resolve())
    if not args.device_project.startswith('/') or not args.device_config.startswith('/'):parser.error('手机项目和配置须为绝对路径')
    if not args.endpoint.startswith('https://'):parser.error('endpoint必须是HTTPS')
    def adb(*parts):return subprocess.run(['adb','-s',args.serial]+list(parts),check=True)
    def termux(script):return adb('shell','-T',device.termux_command(script))
    try:
        adb('get-state');termux('test -f '+shlex.quote(args.device_config)+' && test -d '+shlex.quote(args.device_project))
        cached_download(args.endpoint,args.model_dir,args.offline)
        stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        stage='/data/local/tmp/phone-assistant-vision-'+stamp
        adb('shell','mkdir','-p',stage)
        files=[Path(args.model_dir)/name for name,_,_ in installer.ARTIFACTS]+[ROOT/'scripts/install-vision.py']
        for path in files:adb('push',str(path),stage+'/'+path.name)
        hashes={path.name:installer.checksum(path) for path in files}
        code='''import hashlib,json,shutil
from pathlib import Path
stage=Path(STAGE);project=Path(PROJECT)
for name,digest in HASHES.items():
 h=hashlib.sha256()
 with (stage/name).open('rb') as stream:
  for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
 if h.hexdigest()!=digest:raise ValueError('USB校验失败：'+name)
script=project/'scripts/install-vision.py'
if script.exists():shutil.copy2(script,str(script)+'.bak-usb-'+STAMP)
shutil.copy2(stage/'install-vision.py',script)
print('USB模型和安装脚本校验通过')
'''.replace('STAGE',repr(stage)).replace('PROJECT',repr(args.device_project)).replace('HASHES',repr(hashes)).replace('STAMP',repr(stamp))
        termux(device.python_command(code))
        termux('python '+shlex.quote(args.device_project+'/scripts/install-vision.py')+' --config '+shlex.quote(args.device_config)+' --model-dir '+shlex.quote(stage)+' --no-build')
        adb('shell','rm','-r',stage)
        print('视觉模型已通过USB安装，手机无需联网下载。请从手机Termux重启后台，再测试拍照辨物。')
    except Exception as error:
        print('USB视觉安装未完成：'+str(error));return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
