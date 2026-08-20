# juzhenhao Ports

This file is managed by Local Project Launcher.

## Port Table

| Role | Port | URL |
| --- | ---: | --- |
| Frontend | 3106 | http://localhost:3106 |
| Backend API | 8106 | http://localhost:8106 |
| Media service | 8206 | http://localhost:8206 |
| Admin | 9106 | http://localhost:9106 |
| WebSocket | 8306 | ws://localhost:8306 |

## Local Paths

- Media root: C:/codex/codex/juzhenhao/local-data/media
- Obsidian test vault: C:/codex/codex/juzhenhao/local-data/obsidian

## Commands

- Start: `npm run dev:safe`
- Check ports: use Local Project Launcher or `node scripts/check-ports.js` if generated.
- Repair ports: use Local Project Launcher and confirm before applying changes.

## Do Not Use

- 3000
- 5173
- 8000
- 8080
- 5000
- 3306
- 5432
- 6379

Do not automatically kill unknown processes.
