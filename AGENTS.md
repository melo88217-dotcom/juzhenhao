# Local Project Rules

- Start this project with `npm run dev:safe`.
- Do not use ports 3000, 5173, 8000, or 8080.
- Do not hard-code `localhost:8000` or similar fixed development URLs in business code.
- Read all ports from `.env.development`.
- Vite projects must use `strictPort: true`.
- Backends must read host and port from environment variables.
- Check ports before starting.
- Never automatically kill unknown processes.
- Never silently change locked ports for an existing project.
- Read local media and Obsidian paths from `.env.development`.
