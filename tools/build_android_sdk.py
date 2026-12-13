#!/usr/bin/env python3
"""Standalone SDK-only debug build. Uses installed tools; never downloads or installs."""
import argparse,hashlib,os,shutil,subprocess,tempfile,sys
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile
PROJECT=Path(__file__).resolve().parents[1]
ROOT=PROJECT
def direct_build(env, sdk):
    """SDK-only debug packaging for environments that cannot run a Gradle daemon.

    This does not run Android lint. Keep versions in sync with app/build.gradle.
    """
    sdk = Path(sdk)
    binaries = sdk / 'build-tools/35.0.0'
    android_jar = sdk / 'platforms/android-35/android.jar'
    java = Path(env['JAVA_HOME']) / 'bin'
    source = PROJECT / 'android/app/src/main'
    signing = PROJECT / 'build/phone-assistant-oss-debug.keystore'
    signing.parent.mkdir(parents=True, exist_ok=True)

    def run(command):
        subprocess.run(list(map(str, command)), env=env, check=True)

    if not signing.is_file():
        run([java / 'keytool', '-genkeypair', '-noprompt', '-keystore', signing,
             '-storepass', 'android', '-keypass', 'android', '-alias', 'androiddebugkey',
             '-keyalg', 'RSA', '-keysize', '2048', '-validity', '10000',
             '-dname', 'CN=Phone Assistant Debug,O=Local,C=CN'])
    with tempfile.TemporaryDirectory(prefix='phone-build-') as folder:
        work = Path(folder)
        generated, classes, dex = [work / name for name in ('generated', 'classes', 'dex')]
        for path in (generated, classes, dex):
            path.mkdir()
        # AGP normally injects these fields; use the Gradle configuration as source of truth.
        import re
        config = (PROJECT / 'android/app/build.gradle').read_text()
        def field(name):
            match = re.search(r"\b" + name + r"\s+(?:'([^']+)'|(\d+))", config)
            if not match:
                raise ValueError('缺少构建字段：' + name)
            return match.group(1) or match.group(2)
        namespace = 'http://schemas.android.com/apk/res/android'
        ET.register_namespace('android', namespace)
        manifest = ET.parse(source / 'AndroidManifest.xml')
        manifest.getroot().set('package', field('applicationId'))
        manifest.getroot().set('{' + namespace + '}versionCode', field('versionCode'))
        manifest.getroot().set('{' + namespace + '}versionName', field('versionName'))
        app = manifest.getroot().find('application')
        app.set('{' + namespace + '}debuggable', 'true')
        uses = ET.SubElement(manifest.getroot(), 'uses-sdk')
        for attr in ('minSdk', 'targetSdk'):
            uses.set('{' + namespace + '}' + attr + 'Version', field(attr))
        manifest_path = work / 'AndroidManifest.xml'
        manifest.write(manifest_path, encoding='utf-8', xml_declaration=True)
        run([binaries / 'aapt2', 'compile', '--dir', source / 'res', '-o', work / 'res.zip'])
        run([binaries / 'aapt2', 'link', '-o', work / 'base.apk', '-I', android_jar,
             '--manifest', manifest_path, '--java', generated, work / 'res.zip'])
        run([java / 'javac', '-source', '8', '-target', '8', '-encoding', 'UTF-8',
             '-classpath', android_jar, '-d', classes,
             *sorted((source / 'java').rglob('*.java')), *sorted(generated.rglob('*.java'))])
        run([binaries / 'd8', '--lib', android_jar, '--min-api', field('minSdk'),
             '--output', dex, *sorted(classes.rglob('*.class'))])
        with zipfile.ZipFile(work / 'base.apk', 'a', zipfile.ZIP_DEFLATED) as apk:
            for path in sorted(dex.glob('*.dex')):
                apk.write(path, path.name)
            assets = source / 'assets'
            if assets.is_dir():
                for path in sorted(assets.rglob('*')):
                    if path.is_file(): apk.write(path, 'assets/' + path.relative_to(assets).as_posix())
        run([binaries / 'zipalign', '-f', '4', work / 'base.apk', work / 'aligned.apk'])
        built = PROJECT / 'android/app/build/outputs/apk/direct/phone-assistant-debug.apk'
        built.parent.mkdir(parents=True, exist_ok=True)
        run([binaries / 'apksigner', 'sign', '--ks', signing, '--ks-key-alias', 'androiddebugkey',
             '--ks-pass', 'pass:android', '--key-pass', 'pass:android', '--out', built, work / 'aligned.apk'])
        run([binaries / 'apksigner', 'verify', '--verbose', '--min-sdk-version', field('minSdk'), built])
        run([binaries / 'aapt', 'dump', 'badging', built])
    print('SDK直接打包完成；未运行Gradle或Android lint。')
    return built


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdk',default=os.environ.get('ANDROID_SDK_ROOT') or os.environ.get('ANDROID_HOME'))
    parser.add_argument('--java-home',default=os.environ.get('JAVA_HOME'))
    args=parser.parse_args()
    if not args.sdk:parser.error('Set ANDROID_SDK_ROOT or pass --sdk')
    java=args.java_home
    if not java:
        binary=shutil.which('javac')
        if binary:java=str(Path(binary).resolve().parent.parent)
    if not java:parser.error('Set JAVA_HOME or pass --java-home')
    sdk=Path(args.sdk).expanduser().resolve()
    needed=[sdk/'platforms/android-35/android.jar',sdk/'build-tools/35.0.0/aapt2',Path(java)/'bin/javac']
    missing=[str(f) for f in needed if not f.exists()]
    if missing:parser.error('Install required local tools first: '+', '.join(missing))
    subprocess.run([sys.executable,str(ROOT/'tools/verify_repository.py')],check=True)
    env=dict(os.environ,JAVA_HOME=java,ANDROID_HOME=str(sdk),ANDROID_SDK_ROOT=str(sdk))
    env['PATH']=str(Path(java)/'bin')+os.pathsep+env.get('PATH','')
    built=direct_build(env,sdk)
    output=ROOT/'dist/phone-assistant-oss-debug.apk';output.parent.mkdir(exist_ok=True)
    shutil.copy2(built,output)
    output.with_suffix('.apk.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='utf-8')
    print('Built '+str(output)+'; no phone operation performed.')
if __name__=='__main__':main()
