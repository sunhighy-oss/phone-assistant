#!/usr/bin/env python3
"""Download/check the official GitHub Boot APK, install via ADB, then open once."""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

ROOT=Path(__file__).resolve().parent.parent
NAME='termux-boot-app_v0.8.1+github.debug.apk'
BASE='https://github.com/termux/termux-boot/releases/download/v0.8.1/'


def expected_hash(checksums):
    for line in checksums.splitlines():
        parts=line.split(maxsplit=1)
        if len(parts)==2 and parts[1].strip().lstrip('*')==NAME and re.fullmatch(r'[a-fA-F0-9]{64}',parts[0]):
            return parts[0].lower()
    raise ValueError('官方校验清单中没有找到指定 APK；停止安装')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    args=parser.parse_args()
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    report={'serial':args.serial,'time':stamp,'success':False,'steps':[]}
    def run(label,command,check=True):
        p=subprocess.run(command,capture_output=True,timeout=180)
        out=p.stdout.decode('utf-8','replace');err=p.stderr.decode('utf-8','replace')
        report['steps'].append({'step':label,'code':p.returncode,'stdout':out[-10000:],'stderr':err[-10000:]})
        print(label+': '+('OK' if p.returncode==0 else 'FAILED'),flush=True)
        if check and p.returncode:
            raise RuntimeError(err or out or label+' failed')
        return out
    def adb(label,*parts,**kwargs):return run(label,['adb','-s',args.serial]+list(parts),**kwargs)
    try:
        adb('device','get-state')
        path=adb('termux-installed','shell','pm path com.termux')
        if 'package:' not in path:raise RuntimeError('未找到现有 Termux，停止安装插件')
        boot=adb('boot-check','shell','pm path com.termux.boot',check=False)
        if 'package:' not in boot:
            folder=ROOT/'dist/termux-boot';folder.mkdir(parents=True,exist_ok=True)
            checksums=folder/'checksums-sha256.txt'
            run('download-checksums',['curl','--fail','--location','--silent','--show-error','--retry','2','--max-time','120',BASE+'checksums-sha256.txt','--output',str(checksums)])
            digest=expected_hash(checksums.read_text())
            apk=folder/NAME
            if not apk.exists() or hashlib.sha256(apk.read_bytes()).hexdigest()!=digest:
                partial=folder/(NAME+'.part')
                run('download-apk',['curl','--fail','--location','--silent','--show-error','--retry','2','--max-time','120',BASE+quote(NAME),'--output',str(partial)])
                if hashlib.sha256(partial.read_bytes()).hexdigest()!=digest:
                    partial.unlink(missing_ok=True);raise RuntimeError('APK SHA256 不匹配，未执行安装')
                os.replace(partial,apk)
            report['apk_sha256']=digest
            result=adb('install-boot','install',str(apk))
            if 'Success' not in result:raise RuntimeError('安装器未返回 Success：'+result)
            if 'package:' not in adb('verify-boot','shell','pm path com.termux.boot'):
                raise RuntimeError('安装后未找到插件')
        result=adb('open-boot-once','shell','am start -W -n com.termux.boot/.BootActivity')
        if 'Error:' in result or 'Exception' in result:raise RuntimeError(result)
        report['success']=True
        print('Termux:Boot 已安装并打开一次。接下来允许系统自启动/后台运行，再执行重启验收。')
        return 0
    except Exception as error:
        report['error']=str(error)
        print('未完成：'+str(error))
        if 'INCOMPATIBLE' in str(error) or 'signature' in str(error).lower():
            print('签名不兼容；没有卸载或清除现有 Termux。需要选择与现有 Termux 签名匹配的 Boot APK。')
        return 1
    finally:
        folder=ROOT/'device-results';folder.mkdir(exist_ok=True)
        path=folder/('install-boot-'+stamp+'.json')
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2));path.chmod(0o600)
        print('报告：'+str(path))


if __name__=='__main__':raise SystemExit(main())
