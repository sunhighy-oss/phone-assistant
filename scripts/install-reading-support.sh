#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python3 -m pip install --target "$ROOT/vendor" --upgrade 'pypdf==4.3.1'
PYTHONPATH="$ROOT" python3 -c 'import assistant; from pypdf import PdfReader; print("PDF朗读解析组件已就绪；TXT/EPUB使用Python内置组件")'

if ! command -v antiword >/dev/null; then
  if [[ "${PREFIX:-}" == *com.termux* ]]; then
    pkg install -y antiword
  elif command -v apt-get >/dev/null; then
    if [[ "$(id -u)" == 0 ]]; then apt-get install -y antiword; else sudo apt-get install -y antiword; fi
  else
    echo 'DOC需要antiword组件，请在目标Termux或Linux环境运行本脚本；DOCX使用内置解析器。'
    exit 3
  fi
fi
echo 'DOC/antiword和DOCX解析组件已就绪。请重启助手后台。'
