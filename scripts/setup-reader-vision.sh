#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
CONFIG="${ASSISTANT_CONFIG:-$HOME/.phone-assistant/config.json}"
VISION=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --skip-vision) VISION=0; shift ;;
    *) echo '用法：bash scripts/setup-reader-vision.sh --config 配置路径 [--skip-vision]'; exit 2 ;;
  esac
done
[[ -f "$CONFIG" ]] || { echo "配置文件不存在：$CONFIG"; exit 2; }
bash "$ROOT/scripts/install-reading-support.sh"
VISION_FAILED=0
if [[ "$VISION" == 1 ]]; then
  if ! python3 "$ROOT/scripts/install-vision.py" --config "$CONFIG"; then
    VISION_FAILED=1
    echo '视觉组件尚未就绪；继续重启已安装的朗读后台。可稍后通过Mac USB方式安装视觉模型。'
  fi
fi
ASSISTANT_CONFIG="$CONFIG" bash "$ROOT/scripts/service.sh" restart
if [[ "$VISION_FAILED" == 1 ]]; then
  echo '朗读已就绪，视觉安装未完成。'; exit 1
fi
echo '组件已安装且后台已重启。请安装新版App，并在手机验证辨物、朗读和暂停续读。'
