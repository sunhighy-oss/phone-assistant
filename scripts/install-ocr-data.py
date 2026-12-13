#!/usr/bin/env python3
"""Install pinned official Chinese/English Tesseract data without changing system packages."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from assistant.imaging import ocr_info,OCR_LANGUAGES

REVISION='65727574dfcd264acbb0c3e07860e4e9e9b22185'
REPOSITORY='https://github.com/tesseract-ocr/tessdata_fast.git'


def run(args,timeout=30,cancel=None):
    result=subprocess.run([str(a) for a in args],capture_output=True,check=True,timeout=timeout)
    return result.stdout.decode('utf-8','replace')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',required=True)
    parser.add_argument('--all-translation-languages',action='store_true',help='安装助手支持的全部翻译语言的OCR数据')
    parser.add_argument('--languages',nargs='+',help='需要的Tesseract语言，如jpn rus deu fra；保留中英文和已有本地语言')
    args=parser.parse_args()
    config_path=Path(args.config).expanduser().resolve()
    if not config_path.is_file():raise SystemExit('配置不存在，请先部署助手')
    config=json.loads(config_path.read_text());config['data_dir']=str(config_path.parent/'data')
    languages=set(args.languages or config.get('ocr_languages','chi_sim+eng').split('+'))|{'chi_sim','eng'}
    if args.all_translation_languages:languages.update(OCR_LANGUAGES.values())
    if config.get('tessdata_dir'):
        languages.update(path.stem for path in Path(config['tessdata_dir']).glob('*.traineddata'))
    if any(not re.fullmatch(r'[a-zA-Z0-9_]+',name) for name in languages):raise SystemExit('OCR语言名称无效')
    check_config=dict(config,ocr_languages='+'.join(sorted(languages)))
    if ocr_info(check_config,run)['ready']:
        print('现有 OCR 语言数据已齐，无需重新下载');return
    work=config_path.parent/'ocr-install';work.mkdir(exist_ok=True)
    with (work/'install.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        source=work/'tessdata_fast'
        if not (source/'.git').exists():
            source.mkdir(exist_ok=True)
            subprocess.run(['git','init',str(source)],check=True)
            subprocess.run(['git','-C',str(source),'remote','add','origin',REPOSITORY],check=True)
        subprocess.run(['git','-C',str(source),'fetch','--depth','1','--filter=blob:none','origin',REVISION],check=True)
        actual=run(['git','-C',source,'rev-parse','FETCH_HEAD']).strip()
        if actual!=REVISION:raise SystemExit('源码版本校验失败，停止安装')
        names=[language+'.traineddata' for language in sorted(languages)]+['LICENSE']
        subprocess.run(['git','-C',str(source),'checkout',REVISION,'--']+names,check=True)
        stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        destination=config_path.parent/('ocr-data-'+stamp);destination.mkdir()
        manifest={'repository':REPOSITORY,'revision':REVISION,'files':{}}
        for name in names:
            data=(source/name).read_bytes()
            if name.endswith('.traineddata') and len(data)<1000:raise SystemExit('语言数据异常：'+name)
            (destination/name).write_bytes(data)
            manifest['files'][name]=hashlib.sha256(data).hexdigest()
        (destination/'manifest.json').write_text(json.dumps(manifest,indent=2))
        candidate=dict(check_config);candidate['tessdata_dir']=str(destination)
        if not ocr_info(candidate,run)['ready']:
            raise SystemExit('语言检查未通过；尚未修改配置。若配置要求其他语言，请先安装对应数据。')
        shutil.copy2(config_path,str(config_path)+'.bak-ocr-'+stamp)
        original=json.loads(config_path.read_text());original['tessdata_dir']=str(destination)
        temporary=config_path.with_name(config_path.name+'.ocr-tmp')
        temporary.write_text(json.dumps(original,ensure_ascii=False,indent=2));temporary.chmod(0o600);os.replace(temporary,config_path)
        print('所选语言及中英文 OCR 数据安装成功：'+str(destination))
        print('请从手机 Termux 重启助手以应用新配置。')


if __name__=='__main__':main()
