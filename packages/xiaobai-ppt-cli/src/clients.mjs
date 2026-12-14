import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { skillDirPath, venvPythonPath } from './env.mjs';

export function runClientSetup(appDir, action, clientId, userHome) {
  const script = path.join(skillDirPath(appDir), 'scripts', 'workbench', 'client_setup.py');
  const args = [script, action];
  if (clientId !== undefined) args.push(clientId);
  if (userHome !== undefined) args.push('--home', userHome);
  const result = spawnSync(venvPythonPath(appDir), args, { encoding: 'utf8', windowsHide: true });
  if (result.error) throw result.error;
  if (result.status !== 0 && !(result.status === 1 && result.stdout.trim())) {
    throw new Error(result.stderr.trim() || '无法运行客户端配置，请先修复安装。');
  }
  return JSON.parse(result.stdout);
}
