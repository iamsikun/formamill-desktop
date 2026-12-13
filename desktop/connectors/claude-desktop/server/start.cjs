'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');

function start(configPath) {
  if (!configPath || !path.isAbsolute(configPath)) throw new Error('Expected an absolute path');
  const info = fs.lstatSync(configPath);
  if (!info.isFile() || info.size > 32768) throw new Error('Invalid launch file');
  if (process.getuid && (info.uid !== process.getuid() || (info.mode & 0o022))) {
    throw new Error('Launch file is writable by another user');
  }
  const config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
  if (config.version !== 1 || typeof config.command !== 'string' || !path.isAbsolute(config.command)) {
    throw new Error('Invalid launcher');
  }
  if (typeof config.pairing !== 'string' || !path.isAbsolute(config.pairing)) {
    throw new Error('Invalid pairing path');
  }
  const args = ['--pairing', config.pairing];
  if (config.script !== null) {
    if (typeof config.script !== 'string' || !path.isAbsolute(config.script)) throw new Error('Invalid MCP script path');
    args.unshift(config.script);
  }
  const env = { ...process.env };
  if (config.freecad_app !== undefined) {
    if (typeof config.freecad_app !== 'string' || !path.isAbsolute(config.freecad_app)) throw new Error('Invalid FreeCAD path');
    env.FORMAMILL_FREECAD_APP = config.freecad_app;
  }
  const child = spawn(config.command, args, { env, stdio: 'inherit', shell: false, windowsHide: true });
  child.once('error', () => {
    process.stderr.write('FormaMill could not start its MCP worker. Check the installation paths.\n');
    process.exitCode = 1;
  });
  child.once('exit', (code) => { process.exitCode = code ?? 1; });
  for (const signal of ['SIGTERM', 'SIGINT']) {
    process.once(signal, () => child.kill(signal));
  }
}

try {
  start(process.argv[2]);
} catch {
  process.stderr.write('Select a valid claude-launch.json from FormaMill.\n');
  process.exitCode = 1;
}
