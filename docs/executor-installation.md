# 致雅传媒执行终端安装说明

执行终端安装在实际负责扫码登录和打开 Chrome 的 Windows 运营电脑上，不要求管理服务器与运营电脑是同一台机器。

## 构建

在开发电脑运行：

```powershell
.\scripts\build_executor.ps1
```

生成文件：`dist\ZhiyamediaExecutor.exe`。将这个 exe 复制到运营电脑的固定目录；程序窗口名称仍为“致雅传媒执行终端”。

## 首次配置

1. 管理员在管理平台“执行终端”页面点击“添加运营电脑”，生成 8 位配对码。
2. 配对码 10 分钟内有效且只能使用一次，不要通过公开聊天群发送。
3. 双击执行终端 exe。
4. 填写局域网服务器 API 地址，例如 `http://192.168.1.20:8123/api`。
5. 填写配对码和本机名称，点击“配对并启动”。
6. 管理平台显示终端在线后，将账号绑定到这台终端，再点击账号登录。

配置和每个账号的 Chrome 登录目录只保存在当前 Windows 用户的 `%LOCALAPPDATA%\ZhiyamediaExecutor` 下；设备令牌使用 Windows DPAPI 加密，不能复制到其他 Windows 用户或电脑使用。

## 开机自启

```powershell
.\scripts\install_executor_autostart.ps1 -ExecutablePath "C:\Program Files\ZhiyamediaExecutor\ZhiyamediaExecutor.exe"
```

## 令牌失效或电脑更换

在管理平台“执行终端”页面可停用终端或重置令牌。重置后旧令牌立即失效，需要在运营电脑重新打开配置窗口并填写新令牌；账号换电脑后，还要在“账号管理”重新绑定执行终端。

## 安全边界

- 不保存平台账号密码，扫码和验证码由运营人员处理。
- 不上传 Chrome Cookie 到管理服务器。
- 不自动点击平台最终发布按钮。
- 不加入验证码绕过、浏览器指纹伪造或以逃避检测为目的的鼠标轨迹。
