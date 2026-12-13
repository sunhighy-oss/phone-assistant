#!/usr/bin/env python3
"""ADB deployment with explicit device selection and isolated release directories."""
import argparse
import datetime
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
ENV = ('export PREFIX=/data/data/com.termux/files/usr '
       'HOME=/data/data/com.termux/files/home '
       'TMPDIR=/data/data/com.termux/files/usr/tmp '
       'PATH=/data/data/com.termux/files/usr/bin:/system/bin '
       'LD_LIBRARY_PATH=/data/data/com.termux/files/usr/lib; ')


def python_command(source):
    return 'python -c ' + shlex.quote(source)


def termux_command(script):
    return 'run-as com.termux /system/bin/sh -c ' + shlex.quote(ENV + script)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--update-music','--update-services',dest='update_music',action='store_true',help='更新助手后台、网页和启动工具，保留模型与配置，不启动后台')
    parser.add_argument('--trial-context', type=int, choices=[0,512,768], help='备份并更新 core.py，设置试用窗口及启用播报；需在手机重启后台')
    parser.add_argument('--device-project', help='要更新的手机项目绝对路径')
    parser.add_argument('--capabilities-report',action='store_true',help='通过 USB 查询相机命令和 OCR 数据状态，不拍照')
    parser.add_argument('--voice-report', action='store_true', help='读取最近语音任务、耗时与配置，不执行录音或修改配置')
    parser.add_argument('--device-config', help='手机上的当前 config.json 绝对路径')
    parser.add_argument('--verify-running', action='store_true', help='通过 USB 转发验证从 Termux 应用启动的 18765 测试服务')
    parser.add_argument('--deploy', action='store_true', help='上传独立版本并运行单元测试，不自动安装软件包')
    parser.add_argument('--smoke', action='store_true', help='部署后启动独立端口的测试后台，完成 HTTP 检查后停止')
    args = parser.parse_args()
    if args.capabilities_report:args.verify_running=True
    if args.trial_context is not None or args.update_music:
        if not args.device_project or not args.device_config:
            parser.error('更新需要 --device-project 和 --device-config')
        if args.deploy or args.smoke or args.verify_running or args.voice_report:
            parser.error('试用更新不与其他部署/验证动作混用')
    if args.voice_report:
        args.verify_running = True
        if not args.device_config:
            parser.error('--voice-report 需要 --device-config')
    if args.verify_running and (args.deploy or args.smoke):
        parser.error('--verify-running 不与部署参数混用')
    if args.smoke and not args.deploy:
        parser.error('--smoke 需要 --deploy')
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    report = {'serial': args.serial, 'time': stamp, 'steps': [], 'passed': False}
    out = ROOT / 'device-results'
    out.mkdir(exist_ok=True)

    def command(label, argv, data=None, check=True, timeout=60):
        result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        record = {'step': label, 'code': result.returncode,
                  'stdout': result.stdout.decode('utf-8', 'replace')[-16000:],
                  'stderr': result.stderr.decode('utf-8', 'replace')[-8000:]}
        report['steps'].append(record)
        print(label + ': ' + ('OK' if result.returncode == 0 else 'FAILED'), flush=True)
        if check and result.returncode:
            raise RuntimeError(record['stderr'] or record['stdout'])
        return result

    def adb(label, *parts, **kwargs):
        return command(label, ['adb', '-s', args.serial] + list(parts), **kwargs)

    def termux(label, script, **kwargs):
        return adb(label, 'shell', '-T', termux_command(script), **kwargs)

    try:
        adb('device', 'get-state')
        adb('android', 'shell', 'getprop ro.product.model; getprop ro.build.version.release; getprop ro.product.cpu.abilist')
        # run-as only works with a debuggable Termux package. Fail clearly otherwise.
        termux('termux-access', 'id; test -d "$PREFIX"')
        termux('python', 'python --version && ' + python_command("import json,ssl,sqlite3; print('base modules OK')"))
        termux('packages', 'dpkg --audit; command -v ffmpeg; command -v mpv', check=False)
        if args.trial_context is not None or args.update_music:
            import hashlib, io, tarfile
            names=['assistant/__init__.py','assistant/core.py','assistant/media.py','assistant/server.py','assistant/selection.py','assistant/wake.py','assistant/config.py','assistant/control.py','assistant/imaging.py','assistant/reading.py','assistant/vision.py','assistant/request.py',
                   'web/index.html','web/app.js','web/style.css','requirements.txt','scripts/install-text-support.sh','scripts/setup-startup.py','scripts/install-ocr-data.py','scripts/doctor.py','scripts/install-reading-support.sh','scripts/setup-reader-vision.sh','scripts/install-vision.py','scripts/dependencies.py','dependencies.json']
            payload={name:(ROOT/name).read_bytes() for name in names}
            payload['manifest.json']=json.dumps({name:hashlib.sha256(data).hexdigest() for name,data in payload.items()}).encode()
            payload['apply-update.py']=(ROOT/'scripts/apply-update.py').read_bytes()
            packed=io.BytesIO()
            with tarfile.open(fileobj=packed,mode='w:gz') as archive:
                for name,data in payload.items():
                    entry=tarfile.TarInfo(name);entry.size=len(data);entry.mode=0o600
                    archive.addfile(entry,io.BytesIO(data))
            staging='/data/data/com.termux/files/home/.phone-assistant-staging/'+stamp
            termux('upload-update', 'mkdir -p '+shlex.quote(staging)+' && tar -xz -C '+shlex.quote(staging),data=packed.getvalue())
            argv=['python',staging+'/apply-update.py','--project',args.device_project,'--config',args.device_config]
            if args.trial_context is not None:
                argv.extend(['--context',str(args.trial_context)])
            result=termux('apply-update',' '.join(shlex.quote(part) for part in argv))
            print(result.stdout.decode('utf-8','replace'))
        if args.deploy:
            command('package', [sys.executable, str(ROOT / 'scripts/package.py')])
            archive = ROOT / 'dist/phone-assistant-0.1.0-source.tar.gz'
            release = '/data/data/com.termux/files/home/phone-assistant-releases/' + stamp
            termux('upload', 'mkdir -p ' + shlex.quote(release) + ' && tar -xz -C ' + shlex.quote(release), data=archive.read_bytes())
            project = release + '/phone-assistant'
            report['release'] = project
            termux('unit-tests', 'cd ' + shlex.quote(project) + ' && python -m unittest discover -s tests -v', timeout=180)
            if args.smoke:
                config = release + '/smoke/config.json'
                env = 'export ASSISTANT_CONFIG=' + shlex.quote(config) + '; cd ' + shlex.quote(project) + '; '
                setup = "from assistant.config import load; from pathlib import Path; import json; p=Path(" + repr(config) + "); c=load(p); c.pop('data_dir',None); c.update(port=18765,speak=False); p.write_text(json.dumps(c))"
                try:
                    termux('test-config', env + python_command(setup))
                    termux('start-test-server', env + 'bash scripts/service.sh start')
                    probe = "import json; from urllib.request import urlopen; b='http://127.0.0.1:18765'; h=json.load(urlopen(b+'/api/health')); assert h['service']=='phone-assistant'; assert b'<!doctype html>' in urlopen(b+'/').read(); print('HTTP health and web assets OK')"
                    termux('http-smoke', python_command(probe))
                except Exception:
                    try:
                        log = termux('server-log', 'tail -n 100 ' + shlex.quote(release + '/smoke/data/server.log'), check=False)
                        print(log.stdout.decode('utf-8', 'replace'), flush=True)
                        adb('app-groups', 'shell', 'run-as com.termux id', check=False)
                    except Exception as log_error:
                        report['log_error'] = str(log_error)
                    raise
                finally:
                    termux('stop-test-server', env + 'bash scripts/service.sh stop', check=False)
        if args.verify_running:
            forward = adb('usb-forward', 'forward', 'tcp:0', 'tcp:18765')
            local_port = int(forward.stdout.decode().strip())
            try:
                base = 'http://127.0.0.1:' + str(local_port)
                for path in ['/api/health', '/']:
                    request = Request(base + path, headers={'Host': '127.0.0.1:18765'})
                    with urlopen(request, timeout=10) as response:
                        body = response.read()
                    if path == '/api/health':
                        if json.loads(body).get('service') != 'phone-assistant':
                            raise RuntimeError('服务标识不匹配')
                    elif b'<!doctype html>' not in body:
                        raise RuntimeError('网页资源不匹配')
                if args.voice_report:
                    request = Request(base + '/api/status', headers={'Host': '127.0.0.1:18765'})
                    with urlopen(request, timeout=10) as response:
                        status = json.load(response)
                    report['wake']=status.get('wake',{})
                    report['wake_ui_present']=b'id="wake-start"' in body
                    print('网页包含唤醒控件：'+str(report['wake_ui_present']))
                    print('唤醒状态：'+json.dumps(report['wake'],ensure_ascii=False))
                    tasks = status.get('tasks', [])[-5:]
                    report['voice_tasks'] = tasks
                    print('最近任务：' + json.dumps(tasks, ensure_ascii=False, indent=2))
                    source = """import json,wave
from pathlib import Path
p=Path(CONFIG_PATH)
c=json.loads(p.read_text())
keys=['port','speak','backend','asr_mode','asr_threads','threads','record_seconds','whisper_model','llm_url','wake_enabled','wake_aliases']
r={'config_path':str(p),'settings':{k:c.get(k) for k in keys},'audio':[]}
log=p.parent/'data/tasks.jsonl'
serverlog=p.parent/'data/server.log'
if serverlog.exists():
    with serverlog.open('rb') as stream:
        stream.seek(max(0,serverlog.stat().st_size-12000))
        r['server_log_tail']=stream.read().decode('utf-8','replace')
if log.exists():
    lines=log.read_text().splitlines()[-20:]
    r['recent_completed_tasks']=[json.loads(line) for line in lines]
for task_id in TASK_IDS:
    if len(task_id)!=32 or any(x not in '0123456789abcdef' for x in task_id): continue
    f=p.parent/'data'/task_id/'input.wav'
    if f.exists():
        with wave.open(str(f),'rb') as w:
            r['audio'].append({'task':task_id,'seconds':round(w.getnframes()/w.getframerate(),3),'rate':w.getframerate(),'channels':w.getnchannels(),'bytes':f.stat().st_size})
print(json.dumps(r,ensure_ascii=False,indent=2))
""".replace('CONFIG_PATH', repr(args.device_config)).replace('TASK_IDS', repr([t['id'] for t in tasks if t.get('mode') in ('voice','voice_music')]))
                    diagnostic = termux('voice-config-audio', python_command(source), check=False)
                    print(diagnostic.stdout.decode('utf-8','replace'))
                if args.capabilities_report:
                    request=Request(base+'/api/capabilities',headers={'Host':'127.0.0.1:18765'})
                    with urlopen(request,timeout=15) as response:report['capabilities']=json.load(response)
                    print('拍照/OCR 环境：'+json.dumps(report['capabilities'],ensure_ascii=False,indent=2))
                report['steps'].append({'step': 'usb-http-smoke', 'code': 0})
                print('usb-http-smoke: OK')
            finally:
                adb('remove-usb-forward', 'forward', '--remove', 'tcp:' + str(local_port), check=False)
        report['passed'] = True
    except Exception as error:
        report['error'] = str(error)
        print(str(error), file=sys.stderr)
    finally:
        target = out / ('adb-' + stamp + '.json')
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        os.chmod(str(target), 0o600)
        print('报告：' + str(target))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
