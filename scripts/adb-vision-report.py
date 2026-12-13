#!/usr/bin/env python3
"""Read-only USB vision diagnostics; no capture, model startup or config changes."""
import argparse
import datetime
import importlib.util
import json
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('adb_device',ROOT/'scripts/adb-device.py')
device=importlib.util.module_from_spec(spec);spec.loader.exec_module(device)


def diagnostic_source(config,hash_models=False):
    return 'CONFIG='+repr(config)+'\nHASH_MODELS='+repr(hash_models)+'\n'+'''
import hashlib,json,subprocess
from pathlib import Path
p=Path(CONFIG);config=json.loads(p.read_text());folder=p.parent/'data'
keys=('vision_url','vision_model','vision_bin','llama_bin','vision_model_file','vision_mmproj','threads','context','speak','vision_timeout_s','vision_image_edge','vision_image_max_tokens','vision_max_output_tokens')
report={'config_path':str(p),'settings':{key:config.get(key) for key in keys},'models':{},'logs':{},'vision_tasks':[]}
for key in ('vision_model_file','vision_mmproj'):
 path=Path(config.get(key) or '/nonexistent-model')
 info={'path':str(path),'exists':path.is_file()}
 if path.is_file():
  stat=path.stat();info.update(bytes=stat.st_size,mtime=stat.st_mtime)
  with path.open('rb') as stream:info['header']=stream.read(12).hex()
  if HASH_MODELS:
   digest=hashlib.sha256()
   with path.open('rb') as stream:
    for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
   info['sha256']=digest.hexdigest()
 report['models'][key]=info
for name in ('vision.log','server.log','llama.log','tasks.jsonl'):
 path=folder/name
 if not path.is_file():report['logs'][name]={'exists':False};continue
 with path.open('rb') as stream:
  stream.seek(max(0,path.stat().st_size-131072));tail=stream.read().decode('utf-8','replace')
 lines=tail.splitlines()
 if name=='tasks.jsonl':
  for line in lines:
   try:task=json.loads(line)
   except ValueError:continue
   options=task.get('options') or {}
   if options.get('action')=='describe' or 'vision_s' in task.get('timings',{}) or any(word in task.get('text','') for word in ('辨物','辩物','识别物品','这是什么')):
    report['vision_tasks'].append(task)
  report['vision_tasks']=report['vision_tasks'][-8:]
 else:report['logs'][name]={'exists':True,'tail':'\\n'.join(lines[-120:])}
binary=config.get('vision_bin') or config.get('llama_bin')
if binary:
 for flag in ('--version','--help'):
  try:
   result=subprocess.run([binary,flag],capture_output=True,text=True,timeout=20)
   output=result.stdout+'\\n'+result.stderr
   if flag=='--help':output='\\n'.join(line for line in output.splitlines() if any(word in line for word in ('mmproj','image','ctx-size','no-warmup')))
   report['binary'+flag]={'code':result.returncode,'output':output[-6000:]}
  except Exception as error:report['binary'+flag]={'error':str(error)}
print(json.dumps(report,ensure_ascii=False))
'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--device-config',default='/data/data/com.termux/files/home/.phone-assistant/config.json')
    parser.add_argument('--hash-models',action='store_true',help='额外读取模型全文件校验SHA256，稍慢')
    args=parser.parse_args();report={'serial':args.serial}
    try:
        command=['adb','-s',args.serial,'shell','-T',device.termux_command(device.python_command(diagnostic_source(args.device_config,args.hash_models)))]
        result=subprocess.run(command,capture_output=True,text=True,timeout=180)
        if result.returncode:raise RuntimeError(result.stderr.strip() or result.stdout.strip())
        report['device']=json.loads(result.stdout)
        tasks=report['device']['vision_tasks']
        print('最近辨物任务：'+json.dumps(tasks[-3:],ensure_ascii=False,indent=2))
        print('视觉启动日志：\n'+report['device']['logs'].get('vision.log',{}).get('tail','尚无vision.log'))
    except Exception as error:report['error']=str(error);print('收集失败：'+str(error))
    folder=ROOT/'device-results';folder.mkdir(exist_ok=True)
    target=folder/('vision-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.json')
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2));print('报告：'+str(target))
    return 1 if 'error' in report else 0

if __name__=='__main__':raise SystemExit(main())
