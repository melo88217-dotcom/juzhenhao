const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');
const { spawn, spawnSync } = require('node:child_process');

const root = path.resolve(__dirname, '..');

function readEnvFile(filePath) {
  if (!fs.existsSync(filePath)) return {};

  return Object.fromEntries(
    fs.readFileSync(filePath, 'utf8')
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter((line) => line && !line.startsWith('#') && line.includes('='))
      .map((line) => {
        const separator = line.indexOf('=');
        const key = line.slice(0, separator).trim();
        let value = line.slice(separator + 1).trim();
        if ((value.startsWith('"') && value.endsWith('"')) ||
            (value.startsWith("'") && value.endsWith("'"))) {
          value = value.slice(1, -1);
        }
        return [key, value];
      }),
  );
}

const env = {
  ...readEnvFile(path.join(root, '.env')),
  ...process.env,
  ...readEnvFile(path.join(root, '.env.development')),
};

const portKeys = [
  'FRONTEND_PORT',
  'BACKEND_PORT',
  'MEDIA_PORT',
  'ADMIN_PORT',
  'WEBSOCKET_PORT',
];

function requiredPort(key) {
  const port = Number(env[key]);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error(`${key} is missing or invalid in .env.development`);
  }
  return port;
}

function checkPort(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once('error', () => resolve(false));
    server.once('listening', () => server.close(() => resolve(true)));
    // Bind the wildcard address so an existing 0.0.0.0 or loopback listener
    // is detected consistently on Windows before child processes are spawned.
    server.listen(port, '0.0.0.0');
  });
}

function stopProcessTree(child) {
  if (!child?.pid || child.exitCode !== null) return;
  if (process.platform === 'win32') {
    spawnSync('taskkill', ['/pid', String(child.pid), '/t', '/f'], {
      stdio: 'ignore',
      windowsHide: true,
    });
  } else {
    child.kill('SIGTERM');
  }
}

async function main() {
  const ports = Object.fromEntries(portKeys.map((key) => [key, requiredPort(key)]));
  const results = await Promise.all(
    Object.entries(ports).map(async ([key, port]) => ({ key, port, free: await checkPort(port) })),
  );
  const conflicts = results.filter((result) => !result.free);
  if (conflicts.length) {
    throw new Error(`端口被占用：${conflicts.map(({ key, port }) => `${key}=${port}`).join(', ')}`);
  }

  const python = path.join(root, '.venv', 'Scripts', 'python.exe');
  if (!fs.existsSync(python)) {
    throw new Error('未找到 .venv\\Scripts\\python.exe，请先安装后端依赖');
  }
  if (!fs.existsSync(path.join(root, 'frontend', 'node_modules'))) {
    throw new Error('未找到 frontend/node_modules，请先在 frontend 目录运行 npm install');
  }

  env.CORS_ORIGINS = env.CORS_ORIGINS || [
    `http://localhost:${ports.FRONTEND_PORT}`,
    `http://127.0.0.1:${ports.FRONTEND_PORT}`,
  ].join(',');

  console.log(`[dev:safe] 前端：http://localhost:${ports.FRONTEND_PORT}`);
  console.log(`[dev:safe] API：http://localhost:${ports.BACKEND_PORT}`);

  const logDir = path.join(root, 'runtime-logs');
  fs.mkdirSync(logDir, { recursive: true });
  const backendLogPath = path.join(logDir, 'backend.log');
  const frontendLogPath = path.join(logDir, 'frontend.log');
  const backendLog = fs.openSync(backendLogPath, 'a');
  const frontendLog = fs.openSync(frontendLogPath, 'a');
  console.log(`[dev:safe] 运行日志：${logDir}`);

  const backend = spawn(python, [
    '-m', 'uvicorn', 'app.main:app',
    '--app-dir', 'backend',
    '--host', env.BACKEND_HOST,
    '--port', String(ports.BACKEND_PORT),
    '--no-access-log',
  ], { cwd: root, env, stdio: ['ignore', backendLog, backendLog], windowsHide: true });

  const frontendCommand = process.platform === 'win32' ? (process.env.ComSpec || 'cmd.exe') : 'npm';
  const frontendArgs = process.platform === 'win32'
    ? ['/d', '/s', '/c', 'npm run dev']
    : ['run', 'dev'];
  const frontend = spawn(frontendCommand, frontendArgs, {
    cwd: path.join(root, 'frontend'),
    env,
    stdio: ['ignore', frontendLog, frontendLog],
    windowsHide: true,
  });

  const children = [backend, frontend];
  let stopping = false;
  const stop = (exitCode = 0) => {
    if (stopping) return;
    stopping = true;
    children.forEach(stopProcessTree);
    fs.closeSync(backendLog);
    fs.closeSync(frontendLog);
    process.exit(exitCode);
  };

  for (const child of children) {
    child.once('error', (error) => {
      console.error(`[dev:safe] 子进程启动失败：${error.message}`);
      stop(1);
    });
    child.once('exit', (code) => {
      if (!stopping) {
        console.error(`[dev:safe] 服务意外退出，代码：${code ?? 'unknown'}`);
        stop(code || 1);
      }
    });
  }

  process.once('SIGINT', () => stop(0));
  process.once('SIGTERM', () => stop(0));
}

main().catch((error) => {
  console.error(`[dev:safe] 启动失败：${error.message}`);
  process.exit(1);
});
