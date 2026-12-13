#!/usr/bin/env python3
"""Apply a verified code bundle; preserve config, backup files, rollback copy failures."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
from pathlib import Path


def apply(bundle, project, config, context=None):
    bundle,project,config = map(Path,(bundle,project,config))
    manifest=json.loads((bundle/'manifest.json').read_text())
    for name,digest in manifest.items():
        path=Path(name)
        if path.is_absolute() or '..' in path.parts:
            raise ValueError('更新路径无效')
        data=(bundle/path).read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:
            raise ValueError('校验失败：'+name)
        if name.endswith('.py'):
            compile(data,name,'exec')
    current=json.loads(config.read_text())
    if context is not None:
        current.update(asr_mode='cli',asr_audio_ctx=context,speak=True)
    backup=project/'.updates'/bundle.name
    backup.mkdir(parents=True,exist_ok=False)
    shutil.copy2(config,backup/'device-config.json')
    database=config.parent/'data/music.sqlite3'
    if database.exists():
        with sqlite3.connect(str(database)) as source, sqlite3.connect(str(backup/'music.sqlite3')) as target:
            source.backup(target)
    changed=[]
    try:
        for name in manifest:
            target=project/name
            existed=target.exists()
            if existed:
                (backup/name).parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(target,backup/name)
            changed.append((name,existed))
            target.parent.mkdir(parents=True,exist_ok=True)
            incoming=target.with_name(target.name+'.incoming')
            shutil.copy2(bundle/name,incoming)
            os.replace(incoming,target)
        if context is not None:
            incoming=config.with_name(config.name+'.incoming')
            incoming.write_text(json.dumps(current,ensure_ascii=False,indent=2))
            os.chmod(incoming,0o600); os.replace(incoming,config)
    except Exception:
        for name,existed in reversed(changed):
            if existed: shutil.copy2(backup/name,project/name)
            else: (project/name).unlink(missing_ok=True)
        shutil.copy2(backup/'device-config.json',config)
        raise
    print('更新完成，配置及模型保留。备份：'+str(backup))
    print('请在手机 Termux 中重启后台；完整简繁支持需运行 scripts/install-text-support.sh。')
    return backup


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',required=True)
    parser.add_argument('--config',required=True)
    parser.add_argument('--context',type=int,choices=[0,512,768])
    args=parser.parse_args()
    apply(Path(__file__).resolve().parent, args.project,args.config,args.context)
