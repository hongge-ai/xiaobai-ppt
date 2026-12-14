"""Prepare and launch the local Workbench after platform-specific uv setup."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "skills/ppt-master/scripts/workbench/server.py"
LOCK = ROOT / "projects/.workbench/workbench.lock"
PYTHON = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")


def register_installation() -> None:
    """Share one active workspace with the npm entry point, including legacy installs."""
    home = Path(os.environ.get("XIAOBAI_PPT_HOME") or Path.home() / ".xiaobai-ppt").resolve()
    record = home / "installation.json"
    home.mkdir(parents=True, exist_ok=True)
    existing = home / "app"
    if not record.exists() and not (existing / "pyproject.toml").exists():
        try:
            with record.open("x", encoding="utf-8") as file:
                json.dump({"appDir": str(ROOT)}, file)
            return
        except FileExistsError:
            pass
    if record.exists():
        data = json.loads(record.read_text(encoding="utf-8"))
        if data.get("archive"):
            raise ValueError(f"安装已归档：{data['archive']}。请运行 npx -y xiaobai-ppt init 恢复。")
        existing = Path(data["appDir"])
    if existing.resolve() != ROOT:
        raise ValueError(f"检测到其他安装：{existing}。请从该目录启动，避免项目分散。"
                         "如需独立安装，请另设 XIAOBAI_PPT_HOME。")


def healthy_url(*, stopping: bool = False) -> str | None:
    try:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        port = lock["port"]
        if type(port) is not int or not 1 <= port <= 65535:
            return None
        url = f"http://127.0.0.1:{port}"
        with build_opener(ProxyHandler({})).open(url + "/api/health", timeout=2) as response:
            health = json.load(response)
            if response.status != 200 or health["service"] != "workbench" or health["pid"] != lock["pid"]:
                return None
            if Path(health["repo_root"]).resolve() != ROOT or Path(health["projects_root"]).resolve() != (ROOT / "projects").resolve():
                raise RuntimeError("运行中的工作台项目目录不一致，请先检查安装位置。")
    except (KeyError, TypeError, ValueError, OSError, URLError):
        return None
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if not stopping and health.get("version") != version:
        raise RuntimeError(f"工作台版本不一致（运行中：{health.get('version') or '旧版'}，本地：{version}）。"
                           "请保存任务，运行 start.bat -Stop 或 bash start.sh --stop 后重新启动。")
    return url


def prepare_environment(uv: str, core: bool, repair: bool) -> None:
    marker = ROOT / ".venv/.xiaobai-sync"
    digest = hashlib.sha256()
    for name in ("pyproject.toml", "uv.lock", ".python-version"):
        digest.update((ROOT / name).read_bytes())
    stamp = digest.hexdigest() + (":core" if core else ":full")
    if not repair and PYTHON.exists() and marker.exists() and marker.read_text() == stamp:
        return
    print("正在准备独立 Python 环境，首次安装可能需要几分钟…", flush=True)
    marker.unlink(missing_ok=True)
    command = [uv, "sync"]
    if not core:
        command.append("--all-groups")
    if repair:
        command.append("--reinstall")
    if subprocess.run(command, cwd=ROOT, check=False).returncode:
        raise RuntimeError("依赖同步失败，请检查网络和磁盘空间后重试。")
    marker.write_text(stamp, encoding="ascii")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--core", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--unregister", action="store_true")
    parser.add_argument("--repair", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--uv", default="uv")
    args = parser.parse_args()
    if args.unregister:
        if healthy_url(stopping=True):
            raise RuntimeError("请先停止工作台，再解除关联。")
        record = Path(os.environ.get("XIAOBAI_PPT_HOME") or Path.home() / ".xiaobai-ppt") / "installation.json"
        if record.is_file():
            data = json.loads(record.read_text(encoding="utf-8"))
            if data.get("archive") or Path(data["appDir"]).resolve() != ROOT:
                raise ValueError("登记的是另一处安装，未更改任何文件。")
            if ROOT == (record.parent / "app").resolve():
                raise ValueError("请用 xiaobai-ppt uninstall 归档安装。")
            record.unlink()
        print("已解除当前目录关联。项目和助手配置均未删除。")
        return 0
    if not args.check_only and not args.stop:
        register_installation()
    url = healthy_url(stopping=args.stop)
    if args.stop and not args.check_only:
        if not url:
            print("工作台尚未启动。")
            return 0
        return subprocess.run([str(PYTHON), str(SERVER), "--shutdown"], cwd=ROOT, check=False).returncode
    if url and args.repair:
        raise RuntimeError("请先保存任务并运行 start.bat -Stop 或 bash start.sh --stop，再修复。")
    if not url and args.check_only:
        print("工作台尚未启动。")
        return 0
    if not url:
        prepare_environment(args.uv, args.core, args.repair)
        command = [str(PYTHON), str(SERVER), "--daemon", "--service-only", "--no-browser"]
        subprocess.run(command, cwd=ROOT, check=False)
        url = healthy_url()
        if not url:
            raise RuntimeError("工作台启动失败，请查看 projects/.workbench 下的日志并重试。")
    print(f"工作台已就绪：{url}\nMCP Streamable HTTP：{url}/mcp\n项目目录：{ROOT / 'projects'}")
    print("请在工作台选择要接入的 AI 客户端，未选择不会修改配置。")
    if not args.no_browser and not args.check_only:
        try:
            if os.name == "nt":
                os.startfile(url)
            else:
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.run([opener, url], check=True)
        except (OSError, subprocess.CalledProcessError):
            print("请复制上方工作台地址，在浏览器中打开。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, ValueError, RuntimeError) as exc:
        sys.exit(f"启动失败：{exc} 请检查安装目录和权限。修复环境请运行 start.bat -Repair 或 bash start.sh --repair。")
