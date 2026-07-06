# 执行终端、采集计划与生产化 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让独立运营电脑能够可靠领取指定账号任务、打开真实 Chrome，并让管理员通过页面配置自动采集计划和查看完整命令状态。

**Architecture:** 后端保存终端、账号绑定、命令生命周期和系统采集配置；Windows 执行端只领取绑定给自己的任务并回传阶段状态；前端显示真实状态，不再把“已排队”冒充“已打开”。平台页面选择器继续以独立适配器维护，必须在授权测试账号上验收。

**Tech Stack:** FastAPI、SQLAlchemy、Vue 3、TypeScript、Playwright、PyInstaller、pytest。

---

### Task 1: 账号绑定执行终端与在线校验

**Files:** `backend/app/models.py`, `backend/app/schemas.py`, `backend/app/routers/accounts.py`, `backend/app/routers/executors.py`, `backend/app/services/serializers.py`, `backend/tests/test_api.py`

- [ ] 先写失败测试：账号可绑定终端；离线或未绑定时登录请求返回明确冲突；在线终端只领取绑定任务。
- [ ] 运行 `python -m pytest backend/tests/test_api.py -k executor_binding -q`，确认测试按预期失败。
- [ ] 添加账号终端字段、绑定接口、在线判断和定向领取逻辑；为现有 SQLite 数据库提供非破坏性增量迁移。
- [ ] 重跑定向测试与全部后端测试，确认通过。

### Task 2: 命令生命周期和终端工作台

**Files:** `backend/app/schemas.py`, `backend/app/routers/executors.py`, `executor/agent/client.py`, `executor/agent/main.py`, `frontend/src/views/ExecutorsView.vue`, `frontend/src/types.ts`, `backend/tests/test_api.py`

- [ ] 先写失败测试：命令可列表、取消、重试；阶段包含排队、已领取、Chrome 已打开、等待人工、完成、失败。
- [ ] 实现命令状态 API、阶段回报、超时命令恢复和终端令牌撤销/重置。
- [ ] 执行终端页面展示在线状态、当前任务、队列、最后错误及操作按钮。
- [ ] 账号登录提示根据 API 返回展示真实阶段，不再固定显示“已打开”。

### Task 3: 可视化采集计划

**Files:** `backend/app/models.py`, `backend/app/schemas.py`, `backend/app/routers/settings.py`, `backend/app/services/task_queue.py`, `backend/app/main.py`, `frontend/src/views/SettingsView.vue`, `frontend/src/views/AccountsView.vue`, `backend/tests/test_api.py`

- [ ] 先写失败测试：管理员可读取/修改启用状态、时区和多个 `HH:MM` 时间点；同一账号同一计划日期不重复排队。
- [ ] 保存数据库配置并让调度器动态读取，不依赖重启和 `.env` 修改。
- [ ] 系统设置页面增加采集计划表单、下一次执行时间和保存反馈。
- [ ] 账号管理页面从后端读取计划摘要，移除写死的“每日 06:00”。

### Task 4: Windows 独立执行端交付

**Files:** `executor/agent/config.py`, `executor/agent/main.py`, `executor/requirements.txt`, `executor/zhiyamedia-executor.spec`, `scripts/build_executor.ps1`, `docs/executor-installation.md`, `executor/tests/`

- [ ] 先写失败测试：配置文件校验、服务器连通检查和启动诊断返回可读结果。
- [ ] 增加本地配置文件和首次配置向导，令牌只写入运营电脑用户目录。
- [ ] 使用 PyInstaller 生成 Windows 可执行文件和构建脚本，保留可见 Chrome、独立账号目录和托盘/日志目录边界。
- [ ] 编写安装、注册、启动、开机自启、升级和卸载说明。

### Task 5: 真实平台采集和发布验收框架

**Files:** `executor/agent/adapters/platforms.py`, `executor/agent/adapters/`, `backend/app/routers/executors.py`, `docs/adapter-validation.md`, `executor/tests/`

- [ ] 将五个平台拆成独立适配器，统一登录检查、账号采集、视频采集、发布预检和页面填写接口。
- [ ] 增加页面证据、选择器版本、失败截图路径和原始采集结果回传。
- [ ] 按抖音、小红书、视频号、快手、B站顺序，在公司授权测试账号上逐项验收。
- [ ] 坚持验证码和最终发布人工处理；不加入指纹伪造、验证码绕过或反检测鼠标轨迹。

### Task 6: 生产模式与整体验收

**Files:** `backend/app/config.py`, `backend/app/routers/dashboard.py`, `frontend/src/components/AppShell.vue`, `.env.example`, `compose.yaml`, `README.md`, `backend/tests/`, `frontend/tests/`

- [ ] 正式环境默认关闭演示数据，并在界面明确显示数据模式。
- [ ] 验证执行端离线、登录过期、验证码、上传失败、页面变化和素材不可访问时均安全暂停。
- [ ] 运行 `$env:PYTHONPATH='backend;executor'; .\.venv\Scripts\python.exe -m pytest backend\tests executor\tests -q`。
- [ ] 运行 `npm --prefix frontend run build` 和浏览器关键流程检查。
- [ ] GitHub push 前执行 AGENTS.md 要求的隐私检查并等待用户确认；本计划执行阶段不自动 push。
