#!/usr/bin/env python3
"""Build the native APK; optionally bootstrap a repo-local, checksummed toolchain."""
import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
GRADLE = '8.9'
SDK_TOOLS = {
    ('Darwin','x86_64'): ('mac_x86_64', 'c5a6378ab5cf7e0d5701921405115befff13e9ff7417fb588389338f8bd050f3'),
    ('Darwin','arm64'): ('mac_arm64', '835b62a26162b229b441d1f6d4680383815a270809eb33522c0d480fa5002c4e'),
    ('Linux','x86_64'): ('linux', '4e4c464f145a7512b57d088ac6c278c03c9eea610886b35a5e0804e74eedf583'),
}


def fetch(url):
    with urlopen(Request(url,headers={'User-Agent':'phone-assistant-build/0.2'}),timeout=60) as response:
        return response.read()


def download(url, path, digest):
    if not digest or len(digest) != 64:raise ValueError('缺少有效SHA256')
    path = Path(path)
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest.lower():return
    print('下载：' + url,flush=True)
    partial=path.with_suffix(path.suffix+'.part')
    try:
        with urlopen(Request(url,headers={'User-Agent':'phone-assistant-build/0.2'}),timeout=120) as response, partial.open('wb') as output:
            shutil.copyfileobj(response,output)
        if hashlib.sha256(partial.read_bytes()).hexdigest()!=digest.lower():raise ValueError('SHA256校验失败：'+path.name)
        partial.replace(path)
    finally:partial.unlink(missing_ok=True)


def unzip(archive, destination):
    destination=Path(destination).resolve();destination.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            target=(destination/entry.filename).resolve()
            if destination not in target.parents and target!=destination:raise ValueError('压缩包路径越界')
            bundle.extract(entry,destination)
            if entry.external_attr >> 16 & 0o111 and not entry.is_dir():target.chmod(0o755)


def setup(args):
    tools=ROOT/'.android-tools';tools.mkdir(exist_ok=True)
    env=dict(os.environ)
    # Cache the exact chosen JDK; future builds use it without contacting its API.
    cached_java=tools/'java-home.txt'
    java_home=env.get('JAVA_HOME','')
    if not java_home and cached_java.exists():java_home=cached_java.read_text().strip()
    if java_home and (Path(java_home)/'bin/javac').is_file():
        import re
        version=subprocess.run([str(Path(java_home)/'bin/javac'),'-version'],capture_output=True,text=True)
        if not re.search(r'javac 21(?:\.|$)',version.stdout+version.stderr):java_home=''
    if not java_home or not (Path(java_home)/'bin/javac').is_file():
        system=platform.system();machine=platform.machine()
        os_name={'Darwin':'mac','Linux':'linux'}.get(system)
        arch={'x86_64':'x64','arm64':'aarch64','aarch64':'aarch64'}.get(machine)
        if not os_name or not arch:raise ValueError('自动准备JDK仅支持macOS/Linux x64或ARM64')
        endpoint=f'https://api.adoptium.net/v3/assets/latest/21/hotspot?architecture={arch}&image_type=jdk&os={os_name}&vendor=eclipse'
        assets=json.loads(fetch(endpoint));package=assets[0]['binary']['package']
        archive=tools/'jdk.tar.gz';download(package['link'],archive,package['checksum'])
        with tempfile.TemporaryDirectory(dir=tools) as staging:
            with tarfile.open(archive) as bundle:
                # Python 3.12+ filters prevent archive paths and links from escaping.
                if hasattr(tarfile,'data_filter'):bundle.extractall(staging,filter='data')
                else:
                    base=Path(staging).resolve()
                    for entry in bundle.getmembers():
                        target=(base/entry.name).resolve()
                        if base not in target.parents and target!=base:raise ValueError('JDK包路径越界')
                        if entry.issym() or entry.islnk():
                            link=(target.parent/entry.linkname).resolve() if entry.issym() else (base/entry.linkname).resolve()
                            if base not in link.parents:raise ValueError('JDK链接越界')
                    bundle.extractall(staging)
            source=next(Path(staging).iterdir());destination=tools/'jdk'
            if destination.exists():shutil.rmtree(destination)
            shutil.move(str(source),destination)
        java_home=str(tools/'jdk'/('Contents/Home' if system=='Darwin' else ''))
        cached_java.write_text(java_home)
        (tools/'jdk-source.json').write_text(json.dumps({'url':package['link'],'sha256':package['checksum']},indent=2))
    env['JAVA_HOME']=java_home;env['PATH']=str(Path(java_home)/'bin')+os.pathsep+env.get('PATH','')
    sdk=Path(env.get('ANDROID_HOME') or env.get('ANDROID_SDK_ROOT') or tools/'sdk').expanduser().resolve()
    env['ANDROID_HOME']=str(sdk);env['ANDROID_SDK_ROOT']=str(sdk)
    manager=sdk/'cmdline-tools/15859902/bin/sdkmanager'
    installed=list((sdk/'cmdline-tools').glob('*/bin/sdkmanager'))
    if not manager.is_file() and installed:manager=installed[0]
    if not manager.is_file():
        item=SDK_TOOLS.get((platform.system(),platform.machine()))
        if not item:raise ValueError('当前系统请手动安装Android SDK')
        name,digest=item;archive=tools/'sdk-tools.zip'
        download(f'https://dl.google.com/android/repository/commandlinetools-{name}-15859902_latest.zip',archive,digest)
        with tempfile.TemporaryDirectory(dir=tools) as staging:
            unzip(archive,staging);manager.parent.parent.parent.mkdir(parents=True,exist_ok=True)
            if manager.parent.parent.exists():raise ValueError('SDK工具目录不完整，请检查 '+str(manager.parent.parent))
            shutil.move(str(Path(staging)/'cmdline-tools'),str(manager.parent.parent))
    packages=['platform-tools','platforms;android-35','build-tools;35.0.0']
    missing=not (sdk/'platforms/android-35/android.jar').is_file() or not (sdk/'build-tools/35.0.0/apksigner').is_file() or not (sdk/'platform-tools/adb').is_file()
    if missing:
        if not args.accept_licenses:raise ValueError('首次下载SDK需要接受Android SDK许可。阅读 https://developer.android.com/studio#terms 后加 --accept-licenses 运行。')
        subprocess.run([str(manager),'--sdk_root='+str(sdk),'--licenses'],input='y\n'*100,text=True,env=env,check=True)
        subprocess.run([str(manager),'--sdk_root='+str(sdk)]+packages,env=env,check=True)
    env['PATH']=str(sdk/'platform-tools')+os.pathsep+env['PATH']
    env.setdefault('GRADLE_USER_HOME',str(tools/'gradle-cache'))
    gradle=tools/('gradle-'+GRADLE)/'bin/gradle'
    if not gradle.is_file():
        url=f'https://services.gradle.org/distributions/gradle-{GRADLE}-bin.zip'
        digest=fetch(url+'.sha256').decode().strip().split()[0]
        archive=tools/'gradle.zip';download(url,archive,digest);unzip(archive,tools)
    return str(gradle),env


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootstrap',action='store_true',help='自动下载并校验项目私有构建工具')
    parser.add_argument('--accept-licenses',action='store_true',help='已阅读并接受Android SDK许可')
    parser.add_argument('--install',action='store_true',help='构建成功后通过ADB覆盖安装并打开App，保留数据')
    parser.add_argument('--serial',help='安装时必须指定USB设备序列号')
    args=parser.parse_args()
    if args.install and not args.serial:parser.error('--install 必须同时指定 --serial')
    try:
        if args.bootstrap:gradle,env=setup(args)
        else:
            gradle=shutil.which('gradle');env=dict(os.environ)
            if not gradle:raise ValueError('未找到Gradle。使用 --bootstrap --accept-licenses 自动准备构建环境。')
        subprocess.run([gradle,'--no-daemon','assembleDebug','lintDebug'],cwd=ROOT/'android',env=env,check=True)
        built=ROOT/'android/app/build/outputs/apk/debug/app-debug.apk'
        if not built.is_file():raise ValueError('构建未生成APK')
        output=ROOT/'dist/phone-assistant-debug.apk';output.parent.mkdir(exist_ok=True);shutil.copy2(built,output)
        digest=hashlib.sha256(output.read_bytes()).hexdigest();output.with_suffix('.apk.sha256').write_text(digest+'  '+output.name+'\n')
        print('APK：'+str(output),flush=True)
        if args.install:
            adb=shutil.which('adb',path=env.get('PATH'))
            if not adb:raise ValueError('找不到ADB')
            subprocess.run([adb,'-s',args.serial,'install','-r',str(output)],env=env,check=True)
            subprocess.run([adb,'-s',args.serial,'shell','am','start','-W','-n','local.phone.assistant/.MainActivity'],env=env,check=True)
            subprocess.run([sys.executable,str(ROOT/'scripts/verify-app.py'),'--serial',args.serial],env=env,check=True)
            print('已安装并通过四页导航检查。请在手机验证录音、选歌和相机权限。')
    except Exception as error:
        print('构建/安装未完成：'+str(error),file=sys.stderr);return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
