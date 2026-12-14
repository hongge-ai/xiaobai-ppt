import fs from 'node:fs';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import {
  DEFAULT_PYTHON_MIRROR,
  DEFAULT_REPO_URL,
  DEFAULT_TARBALL_URLS,
  IS_WIN,
  buildUvEnv,
  findGit,
  findUv,
  readWorkbenchHealth,
  venvPythonPath,
  workbenchScriptPath,
} from './env.mjs';

const COPY_SKIP = new Set([
  '.git',
  '.env',
  '.env.local',
  '.workbench',
  '.venv',
  'projects',
  'scratch',
  'node_modules',
  '__pycache__',
  '.pytest_cache',
]);

export function ensureUv(log = console.log) {
  let uv = findUv();
  if (uv) return uv;

  log('未检测到 uv，正在自动安装 uv（不会影响系统 Python）…');
  if (IS_WIN) {
    const ps = spawnSync(
      'powershell',
      [
        '-NoProfile',
        '-ExecutionPolicy',
        'Bypass',
        '-Command',
        '[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12; irm https://astral.sh/uv/install.ps1 | iex',
      ],
      { stdio: 'inherit' },
    );
    uv = findUv();
    if (!uv && ps.status !== 0) {
      log('在线脚本安装失败，尝试通过 winget 安装 uv…');
      spawnSync('winget', ['install', '--id', 'astral-sh.uv', '-e'], { stdio: 'inherit' });
      uv = findUv();
    }
  } else {
    spawnSync('sh', ['-c', 'curl -LsSf https://astral.sh/uv/install.sh | sh'], {
      stdio: 'inherit',
    });
    uv = findUv();
  }

  if (!uv) {
    throw new Error(
      '自动安装 uv 失败。请检查网络后重试，或手动运行：winget install --id astral-sh.uv（Windows）/ brew install uv（macOS）',
    );
  }
  return uv;
}

function copyRepoTree(srcDir, dstDir, backup) {
  fs.mkdirSync(dstDir, { recursive: true });
  for (const entry of fs.readdirSync(srcDir, { withFileTypes: true })) {
    if (COPY_SKIP.has(entry.name) || entry.name.startsWith('.env.')) continue;
    const src = path.join(srcDir, entry.name);
    const dst = path.join(dstDir, entry.name);
    const saved = path.join(backup, entry.name);
    if (fs.lstatSync(dst, { throwIfNoEntry: false })?.isSymbolicLink()) continue;
    if (entry.isDirectory()) {
      copyRepoTree(src, dst, saved);
    } else if (entry.isFile()) {
      if (fs.existsSync(dst)) {
        if (fs.readFileSync(src).equals(fs.readFileSync(dst))) continue;
        fs.mkdirSync(backup, { recursive: true });
        fs.copyFileSync(dst, saved, fs.constants.COPYFILE_EXCL);
      }
      fs.copyFileSync(src, dst);
    }
  }
}

function installTree(src, appDir, log) {
  if (!fs.existsSync(workbenchScriptPath(src)) || !fs.existsSync(path.join(src, 'pyproject.toml'))) {
    throw new Error('来源不是完整的小白 PPT 目录，请检查 --source。');
  }
  if (path.relative(src, appDir) === '') return;
  if (!path.relative(src, appDir).startsWith('..') && !path.isAbsolute(path.relative(src, appDir))) {
    throw new Error('安装位置不能包含在来源目录中，请更换 --dir。');
  }
  const backup = `${appDir}-backup-${Date.now()}`;
  log(`正在同步运行文件 → ${appDir}，如有替换，原文件备份至 ${backup}`);
  copyRepoTree(src, appDir, backup);
}

export function syncAppSource({ appDir, source, log = console.log }) {
  if (source && fs.existsSync(source)) {
    installTree(path.resolve(source), appDir, log);
    return;
  }
  const repoUrl = source || process.env.XIAOBAI_PPT_REPO_URL || DEFAULT_REPO_URL;
  const git = findGit();
  const gitCheckout = fs.existsSync(path.join(appDir, '.git'));
  if (gitCheckout) {
    if (!git) throw new Error('已有 Git 仓库，请安装 Git 后更新，或继续使用当前版本。');
    const pull = spawnSync(git, ['-C', appDir, 'pull', '--ff-only'], { stdio: 'inherit' });
    if (pull.status !== 0) throw new Error('更新未完成，请检查网络及本地修改。');
    return;
  }
  fs.mkdirSync(path.dirname(appDir), { recursive: true });
  const stage = fs.mkdtempSync(`${appDir}-download-`);
  try {
    const archive = /\.tar\.gz$|\.tgz$/i.test(repoUrl);
    if (git && !archive) {
      log('正在下载小白 PPT…');
      const clone = spawnSync(git, ['clone', '--depth', '1', '--', repoUrl, stage], { stdio: 'inherit' });
      if (clone.status === 0) {
        if (!fs.existsSync(workbenchScriptPath(stage))) throw new Error('仓库缺少工作台文件。');
        if (!fs.existsSync(appDir)) fs.renameSync(stage, appDir);
        else installTree(stage, appDir, log);
        return;
      }
    }
    const url = archive ? repoUrl : repoUrl === DEFAULT_REPO_URL && DEFAULT_TARBALL_URLS[0];
    if (!url) throw new Error('无法获取指定仓库，请用 --source 指定本地目录或 HTTPS tar.gz 地址。');
    log('改用压缩包下载，无需 Git…');
    const result = spawnSync('curl', ['-fLsS', '--proto', '=https', '-o', path.join(stage, 'app.tgz'), '--', url], { stdio: 'inherit' });
    if (result.status !== 0) throw new Error('下载失败，请检查网络和 curl，或改用 --source 本地目录。');
    const unpack = spawnSync('tar', ['-xzf', 'app.tgz', '--strip-components=1'], { cwd: stage, stdio: 'inherit' });
    if (unpack.status !== 0) throw new Error('解压失败，请检查 tar，或改用 --source 本地目录。');
    fs.unlinkSync(path.join(stage, 'app.tgz'));
    installTree(stage, appDir, log);
  } finally {
    fs.rmSync(stage, { recursive: true, force: true });
  }
}

export function syncPythonVenv({ uv, appDir, repair = false, coreOnly = false, log = console.log }) {
  const marker = path.join(appDir, '.venv', '.xiaobai-sync');
  fs.rmSync(marker, { force: true });
  const args = ['sync'];
  if (repair) args.push('--reinstall');
  if (!coreOnly) args.push('--all-groups');

  log('正在准备隔离的 Python 3.14 环境与依赖（清华镜像，不污染系统 Python）…');
  const env = buildUvEnv(appDir);
  let run = spawnSync(uv, args, { cwd: appDir, env, stdio: 'inherit' });

  if (run.status !== 0 && !env.UV_PYTHON_INSTALL_MIRROR) {
    log('首次同步未成功，正在切换国内 Python 镜像源重试…');
    const retryEnv = { ...env, UV_PYTHON_INSTALL_MIRROR: DEFAULT_PYTHON_MIRROR };
    run = spawnSync(uv, args, { cwd: appDir, env: retryEnv, stdio: 'inherit' });
  }

  if (run.status !== 0) {
    throw new Error('Python 环境同步失败。请检查网络，或设置 XIAOBAI_PPT_PYTHON_MIRROR 后重试。');
  }
  const hash = createHash('sha256');
  for (const file of ['pyproject.toml', 'uv.lock', '.python-version']) {
    hash.update(fs.readFileSync(path.join(appDir, file)));
  }
  fs.writeFileSync(marker, hash.digest('hex') + (coreOnly ? ':core' : ':full'));
}

export async function startWorkbenchDaemon({ appDir, health, openBrowser = true, log = console.log }) {
  if (health === undefined) health = await readWorkbenchHealth(appDir);
  if (!health) {
    const py = venvPythonPath(appDir);
    const serverPy = workbenchScriptPath(appDir);
    if (!fs.existsSync(py) || !fs.existsSync(serverPy)) {
      throw new Error('运行环境尚未初始化，请先运行：npx -y xiaobai-ppt init');
    }
    log('正在启动本地 Workbench 工作台…');
    const res = spawnSync(py, [serverPy, '--daemon', '--service-only', '--no-browser'], {
      cwd: appDir,
      env: buildUvEnv(appDir),
      stdio: 'inherit',
    });
    if (res.status !== 0) {
      throw new Error('Workbench 启动失败，请查看 projects/.workbench/server.log');
    }
    health = await readWorkbenchHealth(appDir);
  }

  if (!health) {
    throw new Error('Workbench 启动后健康检查未通过，请查看 projects/.workbench/server.log');
  }

  const toml = fs.readFileSync(path.join(appDir, 'pyproject.toml'), 'utf8');
  const version = /^version\s*=\s*["']([^"']+)/m.exec(toml)?.[1];
  if (version && version !== health.version) {
    throw new Error(`工作台版本不一致（运行中：${health.version || '旧版'}，本地：${version}）。请保存任务，运行 xiaobai-ppt stop 后重新启动。`);
  }
  if (openBrowser) {
    openUrl(health.url);
  }
  return health;
}

export function stopWorkbenchDaemon(appDir) {
  const py = venvPythonPath(appDir);
  const serverPy = workbenchScriptPath(appDir);
  if (!fs.existsSync(py) || !fs.existsSync(serverPy)) {
    return false;
  }
  const res = spawnSync(py, [serverPy, '--shutdown'], {
    cwd: appDir,
    env: buildUvEnv(appDir),
    stdio: 'inherit',
  });
  return res.status === 0;
}

function logBrowserFailure(url) { console.warn(`请在浏览器打开 ${url}`); }

export function openUrl(url) {
  try {
    if (IS_WIN) {
      spawn('cmd', ['/c', 'start', '', url], { detached: true, stdio: 'ignore' }).on('error', () => logBrowserFailure(url)).unref();
    } else if (process.platform === 'darwin') {
      spawn('open', [url], { detached: true, stdio: 'ignore' }).on('error', () => logBrowserFailure(url)).unref();
    } else {
      spawn('xdg-open', [url], { detached: true, stdio: 'ignore' }).on('error', () => logBrowserFailure(url)).unref();
    }
  } catch {
    // Best-effort browser open; URL is always printed in console.
  }
}
