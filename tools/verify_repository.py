#!/usr/bin/env python3
import hashlib,json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SKIP={'.git','__pycache__','.venv','build','dist','.gradle','.android-tools'}
FORBIDDEN=re.compile('/'+'Users/|/'+'Volumes/|'+'SQRNW17'+'A25000602|'+'3e39'+'0c4|phone-assistant-releases/'+r'\d{8}-\d{6}|sk-[A-Za-z0-9]{24,}')
def files():
 return sorted(p for p in ROOT.rglob('*') if p.is_file() and not any(x in SKIP for x in p.relative_to(ROOT).parts))
def verify():
 errors=[]
 for name in ('README.md','LICENSE','NOTICE','SOURCE_PROVENANCE.json','EPISODE_LINKS.json','OPEN_SOURCE_STATUS.json','docs/DEPENDENCIES.md'):
  if not (ROOT/name).is_file():errors.append('缺少 '+name)
 for p in files():
  if p.is_symlink():errors.append('不允许符号链接 '+str(p.relative_to(ROOT)));continue
  if p.name in ('.env','local.properties') or p.suffix in ('.jks','.keystore','.gguf','.mp3','.wav'):errors.append('不应分发的文件 '+str(p.relative_to(ROOT)))
  try:
   if FORBIDDEN.search(p.read_text()):errors.append('私人路径/标识模式命中 '+str(p.relative_to(ROOT)))
  except UnicodeDecodeError:errors.append('未审核的二进制 '+str(p.relative_to(ROOT)))
 if errors:raise ValueError('\n'.join(errors))
 return files()
if __name__=='__main__':
 try:print('源码范围检查通过，文件数：',len(verify()))
 except ValueError as error:print(error,file=sys.stderr);raise SystemExit(1)
