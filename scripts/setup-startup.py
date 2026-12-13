#!/usr/bin/env python3
"""Install explicit Termux boot/interactive-shell hooks, preserving existing profiles."""
import argparse
import datetime
import json
import os
import shlex
from pathlib import Path

START='# >>> phone-assistant autostart >>>'
END='# <<< phone-assistant autostart <<<'


def update_block(path, body, backup):
    text=path.read_text() if path.exists() else ''
    if START in text:
        start=text.index(START);end=text.index(END,start)+len(END)
        text=text[:start]+text[end:]
    if path.exists():
        target=backup/path.name
        if not target.exists():target.write_text(path.read_text())
    if body:text=text.rstrip()+'\n'+START+'\n'+body+'\n'+END+'\n'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(text)


def install(project, config, home, disable=False, wake=True):
    project,config,home=map(lambda p:Path(p).expanduser().resolve(),(project,config,home))
    if not (project/'scripts/service.sh').exists():raise ValueError('项目缺少 service.sh')
    current=json.loads(config.read_text())
    if current.get('backend')!='termux':raise ValueError('自启动脚本只支持 Termux，Linux Deploy 需独立服务配置')
    backup=home/'.phone-assistant/startup-backups'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup.mkdir(parents=True)
    (backup/'device-config.json').write_text(config.read_text())
    launcher=home/'.phone-assistant/autostart.sh'
    boot=home/'.termux/boot/20-phone-assistant'
    if disable:
        for file in (launcher,boot):
            if file.exists(): (backup/file.name).write_text(file.read_text());file.unlink()
        for name in ('.bashrc','.bash_profile','.zshrc'):
            path=home/name
            if path.exists():update_block(path,'',backup)
        current['wake_enabled']=False
    else:
        for file in (launcher,boot):
            if file.exists():(backup/file.name).write_text(file.read_text())
        quoted_project,quoted_config=shlex.quote(str(project)),shlex.quote(str(config))
        launcher.write_text('#!'+str(home.parent/'usr/bin/bash')+'\n'+
            'export ASSISTANT_CONFIG='+quoted_config+'\n'+
            'export PATH='+shlex.quote(str(home.parent/'usr/bin'))+':/system/bin:$PATH\n'+
            'command -v termux-wake-lock >/dev/null && termux-wake-lock\n'+
            'exec bash '+quoted_project+'/scripts/service.sh start\n')
        launcher.chmod(0o700)
        body='case $- in *i*) bash '+shlex.quote(str(launcher))+' >> '+shlex.quote(str(home/'.phone-assistant/autostart.log'))+' 2>&1 || true ;; esac'
        # Bash login profiles may bypass .bashrc, so cover both. The service lock is idempotent.
        profile=home/'.bash_profile'
        if not profile.exists():
            prior=next((home/name for name in ('.bash_login','.profile') if (home/name).exists()),None)
            if prior:profile.write_text('. '+shlex.quote(str(prior))+'\n')
        for name in ('.bashrc','.bash_profile','.zshrc'):update_block(home/name,body,backup)
        boot.parent.mkdir(parents=True,exist_ok=True)
        boot.write_text('#!'+str(home.parent/'usr/bin/bash')+'\n'+'bash '+shlex.quote(str(launcher))+' >> '+shlex.quote(str(home/'.phone-assistant/autostart.log'))+' 2>&1\n')
        boot.chmod(0o700)
        current['wake_enabled']=wake
    temp=config.with_name(config.name+'.startup-tmp')
    temp.write_text(json.dumps(current,ensure_ascii=False,indent=2));temp.chmod(0o600);temp.replace(config)
    print('已'+('禁用' if disable else '安装')+'开机/交互终端自启动；备份：'+str(backup))
    if not disable:print('仍需安装同签名 Termux:Boot、打开一次，并允许 Termux/Boot 后台与自启动。')
    return backup


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',required=True)
    parser.add_argument('--disable',action='store_true')
    parser.add_argument('--without-wake',action='store_true')
    args=parser.parse_args()
    install(Path(__file__).resolve().parent.parent,args.config,Path.home(),args.disable,not args.without_wake)
