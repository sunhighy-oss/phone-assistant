"""Offline phone assistant."""
import sys
from pathlib import Path
_vendor = Path(__file__).resolve().parent.parent / 'vendor'
if _vendor.is_dir():
    sys.path.insert(0, str(_vendor))
