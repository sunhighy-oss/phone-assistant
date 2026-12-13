#!/usr/bin/env python3
import hashlib,zipfile
from pathlib import Path
from verify_repository import ROOT,verify
paths=verify();out=ROOT/'dist';out.mkdir(exist_ok=True)
archive=out/(ROOT.name+'-v0.1.0-source.zip')
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
 for p in paths:z.write(p,ROOT.name+'/'+str(p.relative_to(ROOT)))
archive.with_suffix('.zip.sha256').write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n')
print(archive)
