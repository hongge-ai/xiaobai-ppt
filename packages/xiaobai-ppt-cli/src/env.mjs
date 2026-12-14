import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

export const IS_WIN = process.platform === 'win32';
export const DEFAULT_REPO_URL = 'https://github.com/hongge-ai/xiaobai-ppt.git';
export const DEFAULT_TARBALL_URLS = [
  'https://github.com/hongge-ai/xiaobai-ppt/archive/refs/heads/main.tar.gz',
];
export const DEFAULT_PYPI_MIRROR = 'https://pypi.tuna.tsinghua.edu.cn/simple';
export const DEFAULT_PYTHON_MIRROR =
  'https://gh-proxy.com/https://github.com/astral-sh/python-build-standalone/releases/download';

export function resolveHomeDir(customDir) {
  if (customDir) return path.resolve(customDir);
  if (process.env.XIAOBAI_PPT_HOME) return path.resolve(process.env.XIAOBAI_PPT_HOME);
  return path.join(os.homedir(), '.xiaobai-ppt');
}

export function appDirFor(homeDir) {
  const file = path.join(homeDir, 'installation.json');
  if (fs.existsSync(file)) {
    const { appDir } = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (!path.isAbsolute(appDir)) throw new Error(`安装记录损坏，请检查 ${file}`);
    return appDir;
  }
  return path.join(homeDir, 'app');
}

export function venvPythonPath(appDir) {
  return IS_WIN
    ? path.join(appDir, '.venv', 'Scripts', 'python.exe')
    : path.join(appDir, '.venv', 'bin', 'python');
}

export function mcpScriptPath(appDir) {
  return path.join(appDir, 'skills', 'ppt-master', 'scripts', 'mcp_server.py');
}

export function workbenchScriptPath(appDir) {
  return path.join(appDir, 'skills', 'ppt-master', 'scripts', 'workbench', 'server.py');
}

export function skillDirPath(appDir) {
  return path.join(appDir, 'skills', 'ppt-master');
}

export function isAppReady(appDir) {
  return (
    fs.existsSync(venvPythonPath(appDir)) &&
    fs.existsSync(mcpScriptPath(appDir)) &&
    fs.existsSync(workbenchScriptPath(appDir))
  );
}

export function uvCandidateDirs() {
  const home = os.homedir();
  const dirs = [
    path.join(home, '.local', 'bin'),
    path.join(home, '.cargo', 'bin'),
  ];
  if (IS_WIN && process.env.LOCALAPPDATA) {
    dirs.unshift(path.join(process.env.LOCALAPPDATA, 'uv', 'bin'));
  }
  return dirs;
}

export function findUv() {
  const exe = IS_WIN ? 'uv.exe' : 'uv';
  const check = spawnSync(exe, ['--version'], {
    stdio: 'pipe',
    encoding: 'utf8',
    windowsHide: true,
  });
  if (check.status === 0) return exe;

  for (const dir of uvCandidateDirs()) {
    const candidate = path.join(dir, exe);
    if (fs.existsSync(candidate)) {
      const probe = spawnSync(candidate, ['--version'], {
        stdio: 'pipe',
        encoding: 'utf8',
        windowsHide: true,
      });
      if (probe.status === 0) return candidate;
    }
  }
  return null;
}

export function findGit() {
  const exe = IS_WIN ? 'git.exe' : 'git';
  const check = spawnSync(exe, ['--version'], {
    stdio: 'pipe',
    encoding: 'utf8',
    windowsHide: true,
  });
  return check.status === 0 ? exe : null;
}

export function buildUvEnv(appDir) {
  const env = {
    ...process.env,
    PYTHONUTF8: '1',
    UV_PROJECT_ENVIRONMENT: path.join(appDir, '.venv'),
  };
  if (process.env.XIAOBAI_PPT_PYTHON_MIRROR) {
    env.UV_PYTHON_INSTALL_MIRROR = process.env.XIAOBAI_PPT_PYTHON_MIRROR;
  }
  if (process.env.XIAOBAI_PPT_PYPI_MIRROR) {
    env.UV_DEFAULT_INDEX = process.env.XIAOBAI_PPT_PYPI_MIRROR;
  }
  return env;
}

class WorkspaceMismatch extends Error {}

export async function readWorkbenchHealth(appDir) {
  const lockPath = path.join(appDir, 'projects', '.workbench', 'workbench.lock');
  if (!fs.existsSync(lockPath)) return null;
  try {
    const lock = JSON.parse(fs.readFileSync(lockPath, 'utf8'));
    const port = Number(lock.port);
    if (!Number.isInteger(port) || port < 1 || port > 65535) return null;
    const url = `http://127.0.0.1:${port}`;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2000);
    try {
      const res = await fetch(`${url}/api/health`, { signal: controller.signal, redirect: 'error' });
      if (!res.ok) return null;
      const health = await res.json();
      if (health?.service !== 'workbench' || health?.pid !== lock.pid) return null;
      const samePath = (actual, expected) => actual && path.relative(
        fs.realpathSync(actual), fs.realpathSync(expected),
      ) === '';
      if (!samePath(health.repo_root, appDir) || !samePath(health.projects_root, path.join(appDir, 'projects'))) {
        throw new WorkspaceMismatch('运行中的工作台路径不一致，请检查安装位置。');
      }
      return {
        version: health.version,
        url,
        port,
        mcpHttpUrl: health.mcp_http_url || `${url}/mcp`,
        pid: health.pid,
        taskCount: health.task_count ?? 0,
      };
    } finally {
      clearTimeout(timer);
    }
  } catch (err) {
    if (err instanceof WorkspaceMismatch) throw err;
    return null;
  }
}
