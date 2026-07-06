const net = require('node:net');
const fs = require('node:fs');
const path = require('node:path');

function readEnvFile(filePath) {
  if (!fs.existsSync(filePath)) return {};
  return Object.fromEntries(
    fs.readFileSync(filePath, 'utf8')
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter((line) => line && !line.startsWith('#') && line.includes('='))
      .map((line) => {
        const separator = line.indexOf('=');
        return [line.slice(0, separator).trim(), line.slice(separator + 1).trim().replace(/^['"]|['"]$/g, '')];
      }),
  );
}

const root = path.resolve(__dirname, '..');
const env = {
  ...readEnvFile(path.join(root, '.env')),
  ...process.env,
  ...readEnvFile(path.join(root, '.env.development')),
};
const ports = ['FRONTEND_PORT', 'BACKEND_PORT', 'MEDIA_PORT', 'ADMIN_PORT', 'WEBSOCKET_PORT']
  .map((key) => Number(env[key]))
  .filter(Boolean);

function check(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once('error', () => resolve({ port, available: false }));
    server.once('listening', () => server.close(() => resolve({ port, available: true })));
    server.listen(port, '0.0.0.0');
  });
}

Promise.all(ports.map(check)).then((results) => {
  const blocked = results.filter((item) => !item.available);
  if (blocked.length) {
    console.error('Port conflict:', blocked.map((item) => item.port).join(', '));
    process.exit(1);
  }
  console.log('All configured ports are available.');
});
