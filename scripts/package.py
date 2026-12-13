#!/usr/bin/env python3
# Public source pack uses a dedicated allowlist/checker, not the private workspace packer.
import subprocess,sys
from pathlib import Path
subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'tools/package_source.py')],check=True)
