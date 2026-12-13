"""Local process supervisor. Never kills a PID obtained from an unverified pidfile."""
import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen
from .config import load


def get(url):
    with urlopen(url, timeout=2) as response:
        return json.load(response)


def ready(base):
    try:
        return get(base + '/api/health').get('service') == 'phone-assistant'
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('action', choices=['start', 'stop', 'restart', 'status', 'wake-on', 'wake-off'])
    args = parser.parse_args()
    config = load(args.config)
    base = 'http://127.0.0.1:' + str(config['port'])
    lockpath = Path(config['data_dir']) / 'control.lock'
    with lockpath.open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == 'status':
            print('running' if ready(base) else 'stopped')
            return
        if args.action in ('wake-on','wake-off'):
            if not ready(base):raise SystemExit('请先启动助手后台')
            token=get(base+'/api/bootstrap')['token']
            request=Request(base+'/api/wake',data=json.dumps({'enabled':args.action=='wake-on'}).encode(),
                            headers={'Content-Type':'application/json','X-Assistant-Token':token})
            with urlopen(request,timeout=5) as response:print(json.dumps(json.load(response),ensure_ascii=False))
            return
        if args.action in ('stop', 'restart') and ready(base):
            token = get(base + '/api/bootstrap')['token']
            request = Request(base + '/api/shutdown', data=b'{}', headers={
                'Content-Type': 'application/json', 'X-Assistant-Token': token})
            with urlopen(request, timeout=3):
                pass
            end = time.monotonic() + 10
            while ready(base) and time.monotonic() < end:
                time.sleep(.2)
            if ready(base):
                raise SystemExit('后台未停止；请检查日志，不会强杀其他进程')
        if args.action == 'stop':
            print('stopped')
            return
        if ready(base):
            print(base)
            return
        logpath = Path(config['data_dir']) / 'server.log'
        with logpath.open('ab') as log:
            process = subprocess.Popen([sys.executable, '-m', 'assistant.server', '--config', args.config],
                                       stdout=log, stderr=log, start_new_session=True,
                                       cwd=str(Path(__file__).resolve().parent.parent))
        end = time.monotonic() + 15
        while time.monotonic() < end:
            if process.poll() is not None:
                raise SystemExit('启动失败，请查看 ' + str(logpath))
            if ready(base):
                print(base)
                return
            time.sleep(.2)
        raise SystemExit('启动超时，请查看 ' + str(logpath))


if __name__ == '__main__':
    main()
