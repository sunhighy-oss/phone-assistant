#!/usr/bin/env bash
# Run from a downloaded/unpacked release, in Termux or inside Linux Deploy.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROUTE=auto
CHECK_ONLY=0
WITH_MODELS=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --termux) ROUTE=termux ;;
    --linux-deploy) ROUTE=linux ;;
    --check) CHECK_ONLY=1 ;;
    --models) WITH_MODELS=1 ;;
    *) echo "用法: bash install.sh [--termux|--linux-deploy] [--check] [--models]"; exit 2 ;;
  esac
  shift
done
if [[ "$ROUTE" == auto ]]; then
  if [[ "${PREFIX:-}" == *com.termux* ]]; then ROUTE=termux; else ROUTE=linux; fi
fi
printf '部署路线: %s\nCPU: %s\n' "$ROUTE" "$(uname -m)"
if [[ "$ROUTE" == termux ]]; then
  SDK=$(getprop ro.build.version.sdk)
  if [[ "$SDK" -lt 24 ]]; then
    echo 'Android 5/6 需要单独验证的旧版软件源与构建；当前自动安装配置仅覆盖 Android 7+。'
    echo '保留目标兼容要求，但不混装新系统依赖。可使用已验证旧环境，或在 root 手机内选择 Linux Deploy 路线。'
    exit 3
  fi
  command -v pkg >/dev/null || { echo '请先安装兼容的 Termux 应用'; exit 3; }
else
  command -v apt-get >/dev/null || { echo 'Linux Deploy 自动配置当前支持 Debian/Ubuntu apt 环境'; exit 3; }
  command -v python3 >/dev/null || [[ "$CHECK_ONLY" == 0 ]] || { echo '缺少 Python 3'; exit 3; }
fi
[[ "$CHECK_ONLY" == 0 ]] || { echo '预检完成；未安装依赖或修改环境。'; exit 0; }
umask 077
STATE="$HOME/.phone-assistant"
mkdir -p "$STATE" "$STATE/backups"
if [[ -f "$STATE/config.json" ]]; then cp "$STATE/config.json" "$STATE/backups/config-$(date +%Y%m%d-%H%M%S).json"; fi
LOG="$STATE/install-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
trap 'echo "安装失败，退出码 $?；日志: $LOG。现有配置和模型未删除。"' ERR
if [[ "$ROUTE" == termux ]]; then
  pkg update -y
  # Termux is rolling-release: synchronize installed libraries before new packages.
  pkg upgrade -y
  pkg install -y python python-pip termux-api ffmpeg mpv tesseract antiword git cmake clang make curl
else
  if [[ "$(id -u)" == 0 ]]; then SUDO=(); else SUDO=(sudo); fi
  "${SUDO[@]}" apt-get update
  "${SUDO[@]}" apt-get install -y python3 python3-pip ffmpeg mpv antiword tesseract-ocr tesseract-ocr-chi-sim tesseract-ocr-eng git cmake build-essential curl ca-certificates libcurl4-openssl-dev libssl-dev
fi
python3 -c 'import sys; assert sys.version_info >= (3,8), "需要 Python 3.8 或以上"'
# Pure Python text conversion, isolated in project vendor; no NumPy or pip upgrade.
bash "$ROOT/scripts/install-text-support.sh"
# Preserve config on every re-run.
PYTHONPATH="$ROOT" python3 - "$STATE/config.json" "$ROUTE" <<'PY'
import json,sys
from assistant.config import load
from pathlib import Path
p=Path(sys.argv[1]); existed=p.exists(); c=load(p)
if not existed and sys.argv[2]=='linux':
    c.pop('data_dir',None);c['backend']='linux';c['speak']=False
    p.write_text(json.dumps(c,ensure_ascii=False,indent=2))
PY
# These commits are fixed to the revision resolved from upstream before release.
# Runtime installation refuses unresolved pins instead of silently building master.
MODEL_ARGS=()
if [[ "$WITH_MODELS" == 1 ]]; then MODEL_ARGS=(--models); fi
python3 "$ROOT/scripts/dependencies.py" --config "$STATE/config.json" "${MODEL_ARGS[@]}"
chmod +x "$ROOT/scripts/service.sh"
# Fixed-path bridge used by the Android launcher.
cat > "$STATE/phone-assistant-service" <<BRIDGE
#!/usr/bin/env bash
exec bash "$ROOT/scripts/service.sh" "\${1:-start}"
BRIDGE
chmod 700 "$STATE/phone-assistant-service"
if [[ "$ROUTE" == termux ]]; then
  mkdir -p "$HOME/.shortcuts"
  cat > "$HOME/.shortcuts/小荣助手" <<SHORTCUT
#!/usr/bin/env bash
bash "$STATE/phone-assistant-service" start && am start -a android.intent.action.VIEW -d http://127.0.0.1:8765/
SHORTCUT
  chmod 700 "$HOME/.shortcuts/小荣助手"
  echo '请安装同源 Termux:API 应用并授予麦克风/相机权限；快捷方式需 Termux:Widget。'
  echo 'App 启动桥接还需在 Termux 配置 allow-external-apps=true，并在系统设置授权 RUN_COMMAND。'
fi
if [[ "$ROUTE" == termux ]]; then
  python3 "$ROOT/scripts/setup-startup.py" --config "$STATE/config.json"
fi
bash "$ROOT/scripts/service.sh" start
printf '后台与网页已启动。打开 http://127.0.0.1:8765/\n日志: %s\n' "$LOG"
echo '后台就绪不代表模型、麦克风、相机及中文 OCR 全部就绪；请执行功能检查。'
