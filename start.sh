#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

options=()
check_only=false
stop=false
for arg in "$@"; do
    case "$arg" in
        --stop) stop=true; options+=("$arg") ;;
        --core|--repair|--unregister) options+=("$arg") ;;
        --no-browser) options+=("$arg") ;;
        --check-only) check_only=true; options+=("$arg") ;;
        *) echo "未知选项：$arg" >&2; exit 2 ;;
    esac
done

if ! command -v uv >/dev/null; then
    export PATH="$PATH:$HOME/.local/bin:$HOME/.cargo/bin"
fi
if ! command -v uv >/dev/null && ! "$check_only" && ! "$stop"; then
    echo '正在安装 uv…'
    if ! curl -LsSf https://astral.sh/uv/install.sh | sh || ! command -v uv >/dev/null; then
        echo '安装 uv 失败。请检查网络，或手动安装 uv 后重新启动。' >&2
        exit 1
    fi
fi
if command -v uv >/dev/null; then
    uv --version
else
    echo '尚未安装 uv，正常启动时将自动安装。'
fi
if "$check_only" || "$stop"; then
    echo '环境检查完成。'
    if [[ ! -x .venv/bin/python ]]; then
        echo '项目环境尚未创建，正常启动时将自动准备。'
        exit 0
    fi
else
    export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
fi
if [[ -x .venv/bin/python ]]; then
    exec .venv/bin/python scripts/launch_workbench.py "${options[@]}"
fi
exec uv run --no-project --python 3.14 scripts/launch_workbench.py "${options[@]}"
