#!/bin/bash
# 雙擊，再把 DXF、DWG 或整個資料夾拖進視窗。做好的審圖頁會用瀏覽器打開。
here="$(cd "$(dirname "$0")" && pwd)"
export CAD_DROP=mac
# 還沒裝，或裝好以後資料夾搬過位置：（再）裝一次
"$here/.venv/bin/python" -c "" 2>/dev/null || bash "$here/tools/setup/mac.sh"
"$here/.venv/bin/python" -c "" 2>/dev/null && "$here/.venv/bin/python" "$here/cad.py" review --open "$@" && exit
echo
read -n 1 -s -r -p "按任意鍵關掉"
