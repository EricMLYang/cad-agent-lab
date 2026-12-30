#!/bin/bash
# Mac 的安裝，不用管理員密碼。東西都放在這個資料夾的 .venv 和 .cad，整個刪掉就還原。
cd "$(dirname "$0")/../.." || exit 1
export UV_CACHE_DIR="$PWD/.cad/cache" UV_PYTHON_INSTALL_DIR="$PWD/.cad/python" UV_SYSTEM_CERTS=1 UV_LINK_MODE=copy
say() { cat "tools/setup/zh/$1.txt"; }
stop() { echo; echo "  $1"; say fail; exit 1; }
say start
UV="$PWD/.cad/uv/uv"
if [ ! -x "$UV" ]; then
  if command -v uv >/dev/null; then
    UV=uv
  else
    say 1
    case "$(uname -s)-$(uname -m)" in
      Darwin-arm64) name=uv-aarch64-apple-darwin sum=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
      Darwin-x86_64) name=uv-x86_64-apple-darwin sum=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45 ;;
      *) stop "這個安裝檔只給 Mac 用。請先裝 uv，再跑 uv sync" ;;
    esac
    mkdir -p .cad/uv
    curl -sSfL --retry 2 -o .cad/uv/uv.tar.gz "https://github.com/astral-sh/uv/releases/download/0.14.0/$name.tar.gz" || stop "下載不了，看看網路"
    echo "$sum  .cad/uv/uv.tar.gz" | shasum -a 256 -c - >/dev/null || { rm -f .cad/uv/uv.tar.gz; stop "下載的檔跟核對過的不一樣"; }
    tar -xzf .cad/uv/uv.tar.gz -C .cad/uv --strip-components 1 || stop "解不開下載的檔"
    rm -f .cad/uv/uv.tar.gz
  fi
fi
say 2
"$UV" sync -q || stop "套件裝不起來，看上面的訊息"
rm -rf .cad/cache
say 3
.venv/bin/python cad.py doctor --get
