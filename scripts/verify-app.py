#!/usr/bin/env python3
"""ADB smoke check of the installed native App, without playing music or recording."""
import argparse
import datetime
import json
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE='local.phone.assistant'


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--serial',required=True);args=parser.parse_args()
    results=[];root=Path(__file__).resolve().parent.parent
    def adb(*parts):
        result=subprocess.run(['adb','-s',args.serial]+list(parts),capture_output=True,text=True,timeout=35)
        if result.returncode:raise RuntimeError((result.stderr or result.stdout).strip())
        return result.stdout
    def ui():
        adb('shell','uiautomator','dump','/data/local/tmp/phone-assistant-ui.xml')
        source=adb('shell','cat','/data/local/tmp/phone-assistant-ui.xml')
        return ET.fromstring(source)
    try:
        if PACKAGE not in adb('shell','pm','list','packages',PACKAGE):raise RuntimeError('尚未安装小荣App')
        start=adb('shell','am','start','-W','-n',PACKAGE+'/.MainActivity')
        if 'Error' in start:raise RuntimeError(start)
        time.sleep(2)
        tree=ui()
        for name in ('对话','音乐','镜头','设置'):
            if not any(node.get('text')==name for node in tree.iter('node')):raise RuntimeError('未找到原生导航：'+name)
        results.append({'check':'native-navigation','ok':True})
        for tab,heading in [('音乐','我的音乐'),('镜头','看见，再拍照'),('设置','后台与设置'),('对话','和小荣聊一聊')]:
            tree=ui();node=next(n for n in tree.iter('node') if n.get('text')==tab and n.get('clickable')=='true')
            points=list(map(int,re.findall(r'\d+',node.get('bounds',''))))
            if len(points)!=4:raise RuntimeError('无法取得导航位置')
            adb('shell','input','tap',str((points[0]+points[2])//2),str((points[1]+points[3])//2));time.sleep(.5)
            tree=ui()
            if not any(n.get('text')==heading for n in tree.iter('node')):raise RuntimeError(tab+'页面未显示')
            results.append({'check':tab+'-page','ok':True})
        tree=ui();entry=next(n for n in tree.iter('node') if n.get('text')=='文件朗读 / 继续阅读')
        points=list(map(int,re.findall(r'\d+',entry.get('bounds',''))))
        adb('shell','input','tap',str((points[0]+points[2])//2),str((points[1]+points[3])//2));time.sleep(.5)
        tree=ui()
        for label in ('选择文件','朗读风格与语言'):
            if not any(n.get('text')==label for n in tree.iter('node')):raise RuntimeError('朗读页面未显示：'+label)
        results.append({'check':'reader-page','ok':True})
        adb('shell','input','keyevent','4')
        print('原生App四页导航和朗读页面验收通过。录音、辨物、朗读和翻译仍需手机交互实测。')
    except Exception as error:
        results.append({'check':'failure','ok':False,'error':str(error)});print('App验证未通过：'+str(error))
    finally:
        folder=root/'device-results';folder.mkdir(exist_ok=True)
        path=folder/('app-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.json')
        path.write_text(json.dumps({'serial':args.serial,'results':results},ensure_ascii=False,indent=2));print('报告：'+str(path))
    return 0 if results and all(r['ok'] for r in results) else 1

if __name__=='__main__':raise SystemExit(main())
