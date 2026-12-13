#!/usr/bin/env python3
"""Verify Android boot autostart without launching Termux or executing startup hooks."""
import argparse
import datetime
import importlib.util
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.request import Request,urlopen

ROOT=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('device_tools',Path(__file__).with_name('adb-device.py'))
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--config',required=True,help='手机助手配置绝对路径')
    parser.add_argument('--reboot',action='store_true',help='实际重启手机并验证；重启后只解锁，不打开 Termux')
    parser.add_argument('--timeout',type=int,default=180)
    args=parser.parse_args()
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    report={'serial':args.serial,'time':stamp,'boot_verified':False,'steps':[]}
    port=None
    def adb(label,*parts,check=True,record=True):
        p=subprocess.run(['adb','-s',args.serial]+list(parts),capture_output=True,timeout=15)
        if record:report['steps'].append({'step':label,'code':p.returncode,'stdout':p.stdout.decode('utf-8','replace')[-12000:],'stderr':p.stderr.decode('utf-8','replace')[-4000:]})
        if check and p.returncode:raise RuntimeError(p.stderr.decode('utf-8','replace') or label+' failed')
        return p.stdout.decode('utf-8','replace').strip()
    def remote(script):
        return adb('startup-files','shell','-T',helper.termux_command(helper.python_command(script)))
    def http(path):
        request=Request('http://127.0.0.1:'+str(port)+path,headers={'Host':'127.0.0.1:'+str(device_port)})
        with urlopen(request,timeout=3) as response:return json.load(response)
    try:
        adb('device','get-state')
        bootid=adb('boot-id-before','shell','cat /proc/sys/kernel/random/boot_id')
        package=adb('boot-package','shell','pm path com.termux.boot',check=False)
        if 'package:' not in package:
            listed=adb('termux-package-list','shell','pm list packages com.termux',check=False)
            packages={line.strip() for line in listed.splitlines()}
            report['termux_packages']=sorted(packages)
            if 'package:com.termux.boot' not in packages:
                if 'package:com.termux' in packages:
                    raise RuntimeError('已安装 Termux，但未安装 Termux:Boot（com.termux.boot）；手机未重启。请安装同签名插件并打开一次。')
                raise RuntimeError('未查到 Termux:Boot，且包列表查询结果异常；手机未重启，请检查 pm list packages com.termux 的输出')
        source="""import json
from pathlib import Path
p=Path(CONFIG);c=json.loads(p.read_text());h=Path.home()
boot=h/'.termux/boot/20-phone-assistant';launcher=h/'.phone-assistant/autostart.sh'
r={'port':c['port'],'wake_enabled':c.get('wake_enabled',False),'boot_script':boot.is_file(),'launcher':launcher.is_file(),'correct_config':launcher.is_file() and str(p) in launcher.read_text()}
print(json.dumps(r))
""".replace('CONFIG',repr(args.config))
        settings=json.loads(remote(source));report['settings']=settings
        if not all(settings[k] for k in ('boot_script','launcher','correct_config')):raise RuntimeError('自启动脚本缺失或指向其他配置')
        device_port=int(settings['port'])
        if not args.reboot:
            report['configuration_checked']=True
            print('配置检查通过；未重启，不能据此确认开机自启。加 --reboot 执行实际验收。')
            return 0
        print('即将重启手机。重启后请只解锁，不要打开 Termux 或点击启动按钮。',flush=True)
        adb('reboot','reboot')
        deadline=time.monotonic()+args.timeout
        online=False
        while time.monotonic()<deadline:
            try:
                state=adb('wait-device','get-state',check=False,record=False)
                if state=='device':
                    current=adb('wait-boot','shell','cat /proc/sys/kernel/random/boot_id; getprop sys.boot_completed',check=False,record=False).splitlines()
                    if len(current)>=2 and current[0]!=bootid and current[-1]=='1':
                        report['boot_id_after']=current[0];online=True;break
            except (subprocess.TimeoutExpired,OSError):pass
            time.sleep(2)
        if not online:raise RuntimeError('等待重启完成超时；检查 USB 授权并解锁手机')
        port=int(adb('forward','forward','tcp:0','tcp:'+str(device_port)))
        last_error=''
        while time.monotonic()<deadline:
            try:
                health=http('/api/health');status=http('/api/status')
                if health.get('service')!='phone-assistant':raise RuntimeError('服务标识不匹配')
                report['runtime']=status
                if settings['wake_enabled']:
                    wake=status.get('wake',{})
                    if not wake.get('enabled') or wake.get('phase') in ('disabled','error'):
                        raise RuntimeError('后台已启动，但唤醒未就绪：'+str(wake))
                report['boot_verified']=True
                print('开机自启动验证通过；后台已响应，未主动启动 Termux。')
                print('唤醒状态：'+json.dumps(status.get('wake',{}),ensure_ascii=False))
                return 0
            except Exception as error:last_error=str(error)
            time.sleep(2)
        raise RuntimeError('手机已重启，但后台未自动就绪：'+last_error)
    except Exception as error:
        report['error']=str(error);print('验证未通过：'+str(error))
        try:
            logs=adb('boot-log','shell','run-as com.termux /system/bin/tail -n 80 /data/data/com.termux/files/home/.phone-assistant/autostart.log',check=False)
            print(logs)
        except Exception:pass
        return 1
    finally:
        if port is not None:
            try:adb('remove-forward','forward','--remove','tcp:'+str(port),check=False)
            except Exception:pass
        target=ROOT/'device-results'/('startup-'+stamp+'.json');target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps(report,ensure_ascii=False,indent=2));os.chmod(target,0o600)
        print('报告：'+str(target))


if __name__=='__main__':raise SystemExit(main())
