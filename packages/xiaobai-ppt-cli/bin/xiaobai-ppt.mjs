#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import readline from 'node:readline';
import { spawn } from 'node:child_process';
import {
  appDirFor,
  buildUvEnv,
  findUv,
  isAppReady,
  mcpScriptPath,
  readWorkbenchHealth,
  resolveHomeDir,
  venvPythonPath,
  workbenchScriptPath,
} from '../src/env.mjs';
import { runClientSetup } from '../src/clients.mjs';
import {
  ensureUv,
  startWorkbenchDaemon,
  stopWorkbenchDaemon,
  syncAppSource,
  syncPythonVenv,
} from '../src/install.mjs';

function parseArgs(argv) {
  const args = { command: 'start', flags: {} };
  const positional = [];
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === '-h' || token === '--help') {
      args.flags.help = true;
    } else if (token === '--core') {
      args.flags.core = true;
    } else if (token === '--no-browser') {
      args.flags.noBrowser = true;
    } else if (token === '--no-clients') {
      args.flags.noClients = true;
    } else if (token === '--dir' && i + 1 < argv.length) {
      args.flags.dir = argv[++i];
    } else if (token === '--source' && i + 1 < argv.length) {
      args.flags.source = argv[++i];
    } else if (token === '--mcp-mode' && i + 1 < argv.length) {
      args.flags.mcpMode = argv[++i];
    } else if (!token.startsWith('-')) {
      positional.push(token);
    } else {
      throw new Error(`未知参数：${token}`);
    }
  }
  if (positional.length > 0) {
    args.command = positional[0];
  }
  if (positional.length > 1) {
    if (positional.length !== 2 || !['configure', 'restore'].includes(args.command)) {
      throw new Error('参数过多，请运行 xiaobai-ppt --help。');
    }
    args.flags.client = positional[1];
  }
  return args;
}

function printHelp() {
  console.log(`小白 PPT (xiaobai-ppt) — 小白一键安装、工作台启动与统一 MCP 入口

用法：
  npx -y xiaobai-ppt init [选项]     初始化并打开工作台，按需选择 AI 客户端
  npx -y xiaobai-ppt [start]         启动本地 Workbench 工作台并打开浏览器
  npx -y xiaobai-ppt mcp             作为 stdio MCP Server 运行（供 AI 客户端秒级连接）
  npx -y xiaobai-ppt status          检查安装目录与工作台运行状态
  npx -y xiaobai-ppt update          更新程序与依赖
  npx -y xiaobai-ppt repair          重新安装依赖
  npx -y xiaobai-ppt uninstall       归档安装，保留项目和配置
  npx -y xiaobai-ppt clients         列出可选客户端
  npx -y xiaobai-ppt configure <ID>  接入指定客户端
  npx -y xiaobai-ppt restore <ID>    恢复指定客户端的备份
  npx -y xiaobai-ppt stop            关闭后台运行的 Workbench 工作台

常用选项：
  --dir <目录>        指定安装根目录（默认：~/.xiaobai-ppt）
  --source <路径/URL> 指定本地仓库路径或镜像地址
  --core              仅安装核心依赖（跳过可选 PDF/媒体组）
  --no-browser        启动后不自动打开浏览器
  --no-clients        兼容旧参数；默认不修改客户端配置
`);
}

function runMcpUninitializedGuard(homeDir) {
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  rl.on('line', (line) => {
    if (!line.trim()) return;
    let id = null;
    try {
      const msg = JSON.parse(line);
      if (msg && typeof msg === 'object') {
        if (!('id' in msg)) return; // JSON-RPC notification
        id = msg.id;
      }
    } catch {
      process.stdout.write(
        `${JSON.stringify({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } })}\n`,
      );
      return;
    }
    const reply = {
      jsonrpc: '2.0',
      id,
      error: {
        code: -32001,
        message: `xiaobai-ppt 尚未初始化（目录：${homeDir}）。请先在终端运行一次：npx -y xiaobai-ppt init`,
      },
    };
    process.stdout.write(`${JSON.stringify(reply)}\n`);
  });
}

function runMcp(homeDir) {
  const appDir = appDirFor(homeDir);
  if (!isAppReady(appDir)) {
    runMcpUninitializedGuard(homeDir);
    return;
  }

  const py = venvPythonPath(appDir);
  const script = mcpScriptPath(appDir);
  const child = spawn(py, [script], {
    cwd: appDir,
    env: buildUvEnv(appDir),
    stdio: 'inherit',
  });
  child.on('exit', (code, signal) => {
    if (signal) process.kill(process.pid, signal);
    process.exit(code ?? 0);
  });
  child.on('error', (err) => {
    console.error(`启动 xiaobai-ppt MCP 失败：${err.message}`);
    process.exitCode = 1;
  });
}

function register(file, appDir) {
  if (!fs.existsSync(file)) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify({ appDir }), { flag: 'wx' });
  }
}

async function main() {
  const { command, flags } = parseArgs(process.argv.slice(2));
  if (flags.help || command === 'help') return printHelp();
  const homeDir = resolveHomeDir(flags.dir);
  if (command === 'mcp') return runMcp(homeDir);
  const appDir = appDirFor(homeDir);
  const record = path.join(homeDir, 'installation.json');
  const managed = path.relative(path.join(homeDir, 'app'), appDir) === '';
  const archive = fs.existsSync(record) && JSON.parse(fs.readFileSync(record, 'utf8')).archive;
  if (archive) {
    if (command !== 'init') {
      console.log(`已卸载，项目和配置保留在 ${archive}。运行 xiaobai-ppt init 恢复。`);
      if (!['status', 'uninstall'].includes(command)) process.exitCode = 1;
      return;
    }
    if (!managed || fs.existsSync(appDir)) throw new Error(`请先检查安装目录，原安装保留在 ${archive}`);
    fs.renameSync(archive, appDir);
    fs.writeFileSync(record, JSON.stringify({ appDir }));
  }
  const health = await readWorkbenchHealth(appDir);
  const ready = isAppReady(appDir);
  if (command === 'status') {
    console.log(`安装目录：${appDir}\n项目目录：${path.join(appDir, 'projects')}`);
    console.log(`uv：${findUv() || '未安装'}；隔离环境：${ready ? '已就绪' : '未初始化'}`);
    console.log(health ? `运行中：${health.url}（版本 ${health.version || '未知'}，任务数 ${health.taskCount}）` : '工作台未启动');
    if (!ready) console.log('运行 npx -y xiaobai-ppt init 初始化。');
    return;
  }
  if (command === 'stop') {
    if (!health) return console.log('未检测到正在运行的工作台。');
    if (!stopWorkbenchDaemon(appDir)) throw new Error('停止失败，请检查工作台日志。');
    return console.log('工作台已停止。');
  }
  if (['clients', 'configure', 'restore'].includes(command)) {
    if (!ready) throw new Error('请先运行 xiaobai-ppt init。');
    if (command === 'clients') {
      for (const c of runClientSetup(appDir, 'list')) {
        console.log(`${c.id}：${c.label}（${c.configured ? '已配置' : c.detected ? '已检测' : '未检测'}）`);
      }
      return;
    }
    if (!flags.client) throw new Error('请用 xiaobai-ppt clients 查看并指定一个客户端 ID。');
    const result = runClientSetup(appDir, command, flags.client);
    if (!result.ok) throw new Error(result.message);
    return console.log(result.message);
  }
  if (!['init', 'start', 'repair', 'update', 'uninstall'].includes(command)) {
    throw new Error(`未知子命令：${command}（运行 xiaobai-ppt --help 查看帮助）`);
  }
  if (health && !['start', 'init'].includes(command)) {
    throw new Error('请先保存任务并运行 xiaobai-ppt stop，再继续。');
  }
  if (command === 'uninstall') {
    if (!fs.existsSync(record) && !fs.existsSync(appDir)) return console.log('尚未安装。');
    if (managed && fs.existsSync(appDir)) {
      const saved = `${appDir}-archive-${Date.now()}`;
      fs.renameSync(appDir, saved);
      try {
        fs.writeFileSync(record, JSON.stringify({ appDir, archive: saved }));
      } catch (err) {
        fs.renameSync(saved, appDir);
        throw err;
      }
      return console.log(`已卸载，项目和配置完整保留在 ${saved}。运行 xiaobai-ppt init 恢复。`);
    }
    fs.unlinkSync(record);
    return console.log(`已解除关联，原目录及配置未修改：${appDir}`);
  }
  if (!managed && !fs.existsSync(appDir)) throw new Error(`找不到已登记的安装目录 ${appDir}，请恢复目录或先解除关联。`);
  if (command === 'start' && !ready) throw new Error('请先运行 npx -y xiaobai-ppt init。');
  if (!health && (!ready || ['update', 'repair'].includes(command))) {
    const uv = ensureUv();
    if (command === 'update' || !fs.existsSync(workbenchScriptPath(appDir)) || !fs.existsSync(mcpScriptPath(appDir)) || !fs.existsSync(path.join(appDir, 'pyproject.toml'))) {
      if (!managed && !fs.existsSync(path.join(appDir, '.git'))) {
        throw new Error(`当前使用本地目录 ${appDir}，请在原目录更新程序。`);
      }
      syncAppSource({ appDir, source: flags.source });
    }
    syncPythonVenv({ uv, appDir, coreOnly: Boolean(flags.core), repair: command === 'repair' });
  }
  register(record, appDir);
  if (['update', 'repair'].includes(command)) {
    return console.log(`${command === 'repair' ? '修复' : '更新'}完成，运行 xiaobai-ppt start 打开工作台。`);
  }
  const running = await startWorkbenchDaemon({ appDir, health, openBrowser: !flags.noBrowser });
  console.log(`工作台已就绪：${running.url}\nMCP Streamable HTTP：${running.mcpHttpUrl}\n项目目录：${path.join(appDir, 'projects')}`);
  console.log('请在工作台选择要接入的 AI 客户端，未选择不会修改配置。');
}

main().catch((err) => {
  console.error(`错误：${err.message}`);
  process.exitCode = 1;
});
