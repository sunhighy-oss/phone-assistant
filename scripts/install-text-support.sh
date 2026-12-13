#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python3 -m pip install --target "$ROOT/vendor" --upgrade -r "$ROOT/requirements.txt"
PYTHONPATH="$ROOT" python3 -c "from assistant.media import fold; assert fold('音樂與綠袖子') == '音乐与绿袖子'; print('OpenCC 简繁体转换正常')"
echo '请重启后台，然后更新音乐库，使现有索引使用完整简繁体转换。'
