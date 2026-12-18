# Codex Lens for Windows

**让输入框边缘显示剩余额度。** 当剩余额度从 80% 降到 50% 时，顶部的缺口会向两侧扩大，亮起的部分从周长的八成缩短到一半。四个圆角也计入长度。

A local Windows companion and Codex plugin. The illuminated share of the composer perimeter tracks the remaining quota. Built with Python, Qt and a small C# geometry helper. The UI is in Simplified Chinese.

![模拟剩余额度为 80%、50% 和 15% 时的光带](docs/quota-progress.png)

*以上为合成示意图。三个百分比分别表示周额度剩余量。*

## 日常使用

- **输入框**　单击左侧百分比查看会话概览，单击 tok/s 打开请求明细，单击右侧额度查看用量统计。右键菜单可以找回控件。空间不足时，按钮自动收缩或隐藏。
- **额度光带**　优先使用周额度。只提供较短周期时以该周期为准。没有有效记录或额度耗尽时不点亮。光带不接收鼠标事件，可在偏好设置中关闭呼吸效果或整条光带。
- **用量面板**　查看缓存命中率、首 token 延迟、工具调用和关联子任务。可按模型与日期筛选，给本地会话加标签或星标，导出 CSV。

## 安装

面向 64 位 Windows 11。本机需要已登录的 Codex 桌面客户端、支持 `codex plugin` 的 Codex CLI、[Python 3.12](https://www.python.org/downloads/windows/) 或 [uv](https://docs.astral.sh/uv/)，以及 Windows 的 .NET Framework 4.x 编译器。使用 PowerShell，无需管理员权限。

```powershell
git clone https://github.com/Jyan326Warehouse/codex-lens-windows.git
Set-Location codex-lens-windows
.\install.ps1
```

安装程序把组件复制到 `%LOCALAPPDATA%\Programs\CodexLens`，创建独立虚拟环境，安装 PySide6，编译 `Dock.cs`，运行离线测试，注册本地插件源 `lens-local` 和插件 `codex-lens`。如已存在同名目录，安装程序会停止，避免覆盖。首次安装可用 `.\install.ps1 -StartAtLogin` 启用登录自启，或日后在面板中设置。

打开一条本地 Codex 对话，等待输入框出现。看不到控件时，从托盘打开 Lens，或在 Codex 中调用 `$codex-lens`。仅添加 marketplace 不会安装所需的 Windows 组件。不要同时运行两种向同一输入栏绘制光带的工具。

## 只测试，不注册插件

```powershell
.\install.ps1 -CheckOnly
```

该模式只在当前源码目录配置依赖和编译辅助程序。测试采用临时数据库、合成会话和独立测试窗口，覆盖重复计数、CSV、面板切换、可点击区域、不同输入框尺寸和额度动画。可用 `.\.venv\Scripts\python.exe check_neon.py --preview` 重新生成上面的示意图。

## 隐私与统计口径

程序在本机读取 Codex 的会话记录、桌面日志及 SQLite 索引。界面定位使用 Windows 辅助功能公开的控件类型和边界，绘图使用原生子窗口。无需调试端口，也不替换客户端文件。安装依赖需要联网。

会话库在内存中使用标题和目录。偏好、标签和诊断信息保存在 `%LOCALAPPDATA%\CodexLens`。导出会话清单会包含标题及会话 ID。公开报告问题前，请检查截图、CSV 与日志中的隐私信息。

- 输入量已包括缓存，输出量已包括推理。优先读取逐次请求记录，旧格式回退到累计事件。
- 速度根据有完整计时信息的生成事件估算。API 参考价按 [OpenAI 公开价目表](https://developers.openai.com/api/docs/pricing) 的本地快照估算，无法定价的请求不计入金额。以账号实际账单和官方额度为准。
- 只展示本机可读记录。客户端更新可能改变日志结构、控件层级或位置。工具独立于 OpenAI，非官方产品。

## 卸载

在源码目录运行 `.\uninstall.ps1`。它退出 Lens、取消自启、注销插件及其本地源。完成后可自行删除 `%LOCALAPPDATA%\Programs\CodexLens` 和 `%LOCALAPPDATA%\CodexLens`。后一个目录包含本机标签和偏好。卸载不会删除 Codex 聊天记录。

## 许可

本仓库源代码采用 [MIT](LICENSE)。相关项目、依赖与设计参考见 [NOTICES.md](NOTICES.md)。
