"""Checked, resumable artifacts and version-pinned native builds."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent


def download(url, target, digest):
    if not url.startswith('https://') or len(digest) != 64:
        raise ValueError('下载清单必须提供 HTTPS 地址及 SHA256')
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    def checksum(path):
        h = hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(chunk)
        return h.hexdigest()
    if target.exists() and checksum(target) == digest:
        return
    partial = target.with_name(target.name + '.part')
    offset = partial.stat().st_size if partial.exists() else 0
    request = Request(url, headers={'Range': 'bytes=' + str(offset) + '-'} if offset else {})
    with urlopen(request, timeout=60) as response:
        append = offset and response.status == 206
        if append and not response.headers.get('Content-Range', '').startswith('bytes ' + str(offset) + '-'):
            raise ValueError('服务器返回错误的续传偏移')
        with partial.open('ab' if append else 'wb') as output:
            shutil.copyfileobj(response, output)
    if checksum(partial) != digest:
        partial.unlink()
        raise ValueError('SHA256 不匹配，拒绝安装：' + target.name)
    os.replace(str(partial), str(target))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--models', action='store_true')
    args = parser.parse_args()
    path = Path(args.config)
    config = json.loads(path.read_text())
    manifest = json.loads((ROOT / 'dependencies.json').read_text())
    for name, item in manifest['native'].items():
        binary = Path(config[item['config_key']]).expanduser()
        if binary.is_file():
            print('复用已有程序：', binary)
            continue
        revision = item['revision']
        if len(revision) != 40 or any(c not in '0123456789abcdef' for c in revision):
            raise SystemExit('尚未锁定源码版本：' + name)
        source = path.parent / 'builds' / (name + '-' + revision[:12])
        if not (source / '.git').exists():
            subprocess.run(['git', 'clone', '--filter=blob:none', item['url'], str(source)], check=True)
        subprocess.run(['git', '-C', str(source), 'checkout', '--detach', revision], check=True)
        subprocess.run(['cmake', '-S', str(source), '-B', str(source / 'build'),
                        '-DCMAKE_BUILD_TYPE=Release', '-DGGML_OPENMP=OFF', '-DGGML_NATIVE=OFF'], check=True)
        subprocess.run(['cmake', '--build', str(source / 'build'), '--target', item['target'], '-j2'], check=True)
        config[item['config_key']] = str(source / 'build/bin' / item['target'])
        path.write_text(json.dumps(config, ensure_ascii=False, indent=2))
    if args.models:
        for item in manifest['models']:
            target = path.parent / 'models' / item['filename']
            download(item['url'], target, item['sha256'])
            config[item['config_key']] = str(target)
        path.write_text(json.dumps(config, ensure_ascii=False, indent=2))
    else:
        print('未自动下载大模型；可复用 config.json 里的现有模型，或使用 --models。')


if __name__ == '__main__':
    main()
