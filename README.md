# 致雅传媒矩阵管理平台

面向公司内部运营团队的局域网矩阵管理系统。首版覆盖抖音、视频号、小红书和快手，提供矩阵数据看板、账号及视频数据、素材库、矩阵发布任务、人工发布确认、执行终端和审计日志。

## 已实现

- Vue 3 + TypeScript + ECharts 深色数据驾驶舱和八个业务页面。
- FastAPI、SQLAlchemy、PostgreSQL/SQLite 数据层和 JWT 角色鉴权。
- 账号每日快照、视频数据、数据聚合及 Excel 导出。
- 视频素材上传、平台文案覆盖、发布任务拆分、预约到点执行、失败重试和人工确认。
- Windows 独立桌面助手、一次性配对码、账号独立 Chrome 目录和四平台适配器接口。
- PostgreSQL、Redis、前后端的局域网 Compose 部署配置。
- 每日定时采集、人工补采、账号健康状态恢复/降级和异常转人工机制。
- 执行端人工登录窗口、发布作品链接登记和操作审计。
- 账号绑定指定执行终端、在线校验、命令队列、取消重试和等待人工状态。
- 可视化采集计划，支持开关、时区、分钟和多个每日时间点。
- 顶部明确标识真实、演示或混合数据模式，正式环境默认关闭演示数据。

真实创作者后台会持续变化。四个平台的上传和数据采集必须使用公司自有测试账号完成验收，状态见 [适配器验收清单](docs/adapter-validation.md)。系统不包含验证码绕过、指纹伪装、代理/IP池或自动点击最终发布。

## 本地启动（Windows）

环境要求：Node.js 24+、Python 3.13/3.14、Chrome。

首次安装依赖后，通过 Local Project Launcher 的“启动”按钮启动，或在项目根目录运行：

```powershell
npm run dev:safe
```

访问：

- 管理台：<http://127.0.0.1:3106>
- API 文档：<http://127.0.0.1:8106/docs>

## 单机独立安装版

可生成包含管理页面、FastAPI、SQLite、本机执行终端和 Chromium 的 Windows 安装包。安装后的电脑不依赖开发电脑，也不需要预装 Python、Node.js 或 Docker：

```powershell
npm install
npm run package:win
```

安装包生成到 `release/致雅传媒矩阵管理平台-1.2.0-激活直达版-Setup.exe`，安装向导支持选择目标文件夹。机器码激活成功后，软件会自动建立本机管理会话并直接进入仪表盘，不需要手动输入账号密码。安装、小红书私信和激活码签发方式见 [单机独立版安装说明](docs/windows-standalone-installer.md)与[机器码激活说明](docs/license-activation.md)。

## 执行端

正式使用推荐构建独立 exe，运营电脑不需要复制完整项目：

```powershell
.\scripts\build_executor.ps1
```

安装和首次配置见 [执行终端安装说明](docs/executor-installation.md)。开发阶段仍可按下面方式从源码运行：

1. 使用超级管理员在“执行终端”页面为运营电脑生成 8 位配对码。
2. 在目标电脑打开桌面助手，填写服务器 API 地址和配对码。
3. 配对成功后，设备凭证使用 Windows DPAPI 加密保存，桌面助手会自动启动。

开发调试也可以继续使用环境变量：

```powershell
$env:EXECUTOR_ID = "后台生成的终端 ID"
$env:EXECUTOR_TOKEN = "后台只显示一次的终端令牌"
$env:EXECUTOR_API_URL = "http://局域网服务器IP:8106/api"
$env:EXECUTOR_BROWSER_MODE = "automated"
.\scripts\start_executor.ps1
```

`EXECUTOR_BROWSER_MODE=automated` 由桌面助手启动普通 Chrome，并通过仅监听本机的 CDP 通道连接；每个账号使用独立用户目录。数据采集优先读取创作者后台页面自身返回的 JSON，失败时再使用已验收的 DOM 选择器。最终发布按钮仍由运营人员点击。

执行端会使用 `executor/profiles/<account-id>` 保存独立 Chrome 用户目录。该目录已被 Git 忽略，不应备份到公共仓库。

管理员可在“系统设置 → 数据采集计划”中配置开关、时区和多个每日时间点，保存后立即生效。`.env` 中的 `APP_TIMEZONE` 和 `DAILY_SYNC_HOUR` 仅作为首次初始化默认值。预约发布时间统一转为 UTC 保存，到点后才进入执行队列。

## 局域网生产部署

安装 Docker 的服务器上：

```powershell
Copy-Item .env.example .env
# 在 .env 中增加并替换 POSTGRES_PASSWORD、JWT_SECRET、BOOTSTRAP_ADMIN_PASSWORD、LAN_HOST
docker compose up -d --build
```

`STORAGE_HOST_PATH` 可指向服务器本地目录或已挂载的公司 NAS。生产环境将 `SEED_DEMO_DATA=false`。

## 验证

```powershell
$env:PYTHONPATH = "backend;executor"
.\.venv\Scripts\python.exe -m pytest backend\tests executor\tests -q
Set-Location frontend
npm run build
```

## 关键目录

- `frontend/`：管理台。
- `backend/`：内部 API、数据模型和任务状态机。
- `executor/`：Windows 本地浏览器执行端。
- `storage/`：运行时素材，不进入 Git。
- `docs/design/dashboard-concept.png`：基于参考图整理的主仪表盘设计基准。
