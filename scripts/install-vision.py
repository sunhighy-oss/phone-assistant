#!/usr/bin/env python3
"""Install a checksummed lightweight vision model without replacing the chat model."""
import argparse
import datetime
import json
import hashlib
import sys
import shutil
import subprocess
from pathlib import Path
from dependencies import download

ARTIFACTS=[('SmolVLM-500M-Instruct-Q8_0.gguf','9d4612de6a42214499e301494a3ecc2be0abdd9de44e663bda63f1152fad1bf4','vision_model_file'),
           ('mmproj-SmolVLM-500M-Instruct-Q8_0.gguf','d1eb8b6b23979205fdf63703ed10f788131a3f812c7b1f72e0119d5d81295150','vision_mmproj')]
ROOT=Path(__file__).resolve().parent.parent


def supports(binary):
    if not binary.is_file():return False
    result=subprocess.run([str(binary),'--help'],capture_output=True,text=True,timeout=30)
    return result.returncode==0 and '--mmproj' in result.stdout+result.stderr


def checksum(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()


def install_local(source,target,digest):
    source,target=Path(source),Path(target)
    if not source.is_file() or checksum(source)!=digest:raise ValueError('本地模型缺失或SHA256不匹配：'+source.name)
    if target.is_file() and checksum(target)==digest:return
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary=target.with_name(target.name+'.usb-part')
    try:
        shutil.copyfile(source,temporary)
        if checksum(temporary)!=digest:raise ValueError('模型复制校验失败：'+target.name)
        temporary.replace(target)
    finally:temporary.unlink(missing_ok=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--config',required=True)
    parser.add_argument('--model-dir',help='从本地目录安装，校验SHA256，不联网下载模型')
    parser.add_argument('--no-build',action='store_true',help='已有程序不支持视觉时直接报错，不尝试联网构建')
    args=parser.parse_args()
    path=Path(args.config).expanduser().resolve();config=json.loads(path.read_text())
    binary=Path(config.get('vision_bin') or config['llama_bin']).expanduser()
    if not supports(binary):
        if args.no_build:raise ValueError('现有llama-server不支持视觉，请先在手机Termux中运行安装脚本完成原生程序构建')
        item=json.loads((ROOT/'dependencies.json').read_text())['native']['llama.cpp']
        source=path.parent/'builds'/('vision-llama-'+item['revision'][:12])
        source.parent.mkdir(parents=True,exist_ok=True)
        if not (source/'.git').exists():subprocess.run(['git','clone','--filter=blob:none',item['url'],str(source)],check=True)
        subprocess.run(['git','-C',str(source),'checkout','--detach',item['revision']],check=True)
        subprocess.run(['cmake','-S',str(source),'-B',str(source/'build'),'-DCMAKE_BUILD_TYPE=Release','-DGGML_OPENMP=OFF','-DGGML_NATIVE=OFF'],check=True)
        subprocess.run(['cmake','--build',str(source/'build'),'--target','llama-server','-j2'],check=True)
        binary=source/'build/bin/llama-server'
        if not supports(binary):raise ValueError('构建的llama-server不支持视觉投影；配置未修改')
    for name,digest,key in ARTIFACTS:
        target=path.parent/'models/vision'/name
        print('下载/校验：'+name,flush=True)
        if args.model_dir:install_local(Path(args.model_dir)/name,target,digest)
        else:download('https://huggingface.co/ggml-org/SmolVLM-500M-Instruct-GGUF/resolve/72e986006ef53e37cdd3f6d4241c90b0f01df376/'+name,target,digest)
        config[key]=str(target)
    backup=str(path)+'.vision-bak-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S');shutil.copy2(path,backup)
    config.update(vision_bin=str(binary),vision_model='local-vision',vision_url='http://127.0.0.1:8082')
    temporary=path.with_name(path.name+'.vision-tmp');temporary.write_text(json.dumps(config,ensure_ascii=False,indent=2));temporary.chmod(0o600);temporary.replace(path)
    print('视觉模型已就绪（约546MB下载），原聊天模型与配置已保留；备份：'+backup)
    print('请重启后台，再从App镜头页面执行拍照辨物。首次加载和识别速度仍需手机实测。')

if __name__=='__main__':
    try:main()
    except Exception as error:
        print('视觉安装未完成：'+str(error)+'\n可在Mac运行 scripts/adb-vision.py，通过USB离线传入模型。',file=sys.stderr)
        raise SystemExit(1)
