#!/bin/bash
# 雙擊，再把 DXF、DWG 或整個資料夾拖進視窗。做好的審圖頁會用瀏覽器打開。
here="$(cd "$(dirname "$0")" && pwd)"
[ -x "$here/.venv/bin/python" ] || bash "$here/tools/setup/mac.sh"
[ -x "$here/.venv/bin/python" ] && "$here/.venv/bin/python" "$here/cad.py" review --open "$@"
echo
read -n 1 -s -r -p "按任意鍵關掉"
