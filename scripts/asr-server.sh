#!/usr/bin/env bash
# Keep in a separate Termux session. Ctrl+C stops this ASR server.
set -euo pipefail
CONFIG=${ASSISTANT_CONFIG:-"$HOME/.phone-assistant/config.json"}
exec python3 - "$CONFIG" <<'PY'
import json, os, sys
from pathlib import Path
c=json.loads(Path(sys.argv[1]).read_text())
binary=Path(c.get('whisper_server_bin', str(Path(c['whisper_bin']).parent/'whisper-server'))).expanduser()
if not binary.is_file():
    raise SystemExit('缺少 '+str(binary)+'。在对应 whisper.cpp 源码目录执行：cmake --build build --target whisper-server -j2')
args=[str(binary), '-m', c['whisper_model'], '-l', 'zh',
      '-t', str(c.get('asr_threads',c.get('threads',4))),
      '-bs', '5', '-bo', '5', '--host', '127.0.0.1', '--port', '8083']
print('常驻 ASR：加载原 small 模型；监听本机 8083。保持本会话运行。',flush=True)
os.execv(str(binary),args)
PY
