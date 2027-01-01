# 双 AI 协作中心 | DualAI Hub

Windows 桌面预览版 · Codex × Antigravity · 中文界面

让两个 AI 各自提出方案，再对照证据找出分歧。也可以指定一方执行、另一方审查，在同一个窗口里查看工具进度、权限请求和文件变更。

[English quick start](README.en.md) · [隐私与权限](SECURITY.md) · [验收清单](REVIEW.md) · [第三方组件](THIRD_PARTY.md)

![协作中心首次启动界面](preview.png)

**当前版本为 Windows x64 源码预览候选版。** 本机已完成双账号协作实测，跨电脑安装仍待验证。仓库不提供已签名安装包。

项目源码采用 [MIT 许可证](LICENSE)。[第三方组件和服务](THIRD_PARTY.md)遵循各自的许可与服务条款。

## 第一次试用

1. 按下方步骤构建并启动，点击首页的「模型与推理」并刷新。确认两边都能获取模型列表。若 Codex 提示未检测到登录账号，请先在客户端检查登录状态。
2. 保持「仅聊天」，点击「比较两种计费方案」。程序会切换为 C 模式并填写草稿，不会自动发送。
3. 检查内容后点击「发送」。示例不需要附件。

> 甲方案每月固定 100 元，乙方案每次 3 元。估计每月使用 20 到 50 次。请独立算出临界点，给出选择依据，再检查对方有没有忽略整数次数和用量波动。

第一轮双方分别作答。下一轮互相检查，再分别给出最终意见。可以观察双方是否都指出第 34 次起甲方案更省。C 模式完整执行包含六次模型调用，可能消耗两边的账户额度。

## 选择工作方式

| 模式 | 流程 | 适合的任务 |
| --- | --- | --- |
| A | Codex 执行 → Antigravity 审查 → Codex 修订 | 实现与测试 |
| B | Antigravity 执行 → Codex 审查 → Antigravity 修订 | 文档与分析 |
| C | 并行独立提案 → 交叉质疑 → 分别定稿 | 比较方法和核对假设 |
| D | 按任务关键词选择流程，或拆分后复核 | 代码与报告同时交付 |
| E | 指定一方、轮流发言或分别派发 | 自由讨论与手动分工 |

独立提案仅控制本轮消息的分发。已有会话可能保留之前的上下文，需要独立判断时建议新建对话。并行任务请指定不同输出文件。

## 从源码运行

准备 Windows x64、.NET Framework 4.8（含 Framework64 的 csc.exe）、WebView2 Runtime 和 Python 3.12+。基础功能使用 Python 标准库，文件夹选择需要 tkinter。PDF 文字预览可选用 PyMuPDF，未安装时仅保留文件信息。Codex 需要支持 app-server，Antigravity 需要支持 agy acp。两端由用户自行安装及登录。本项目不附带模型或账号。

在源码目录打开 PowerShell，先检查 Python，再构建。

~~~powershell
python --version
python -B tests/test_hub.py
python -B tests/test_release.py
powershell -ExecutionPolicy Bypass -File .\build.ps1
.\dist\DualAI-Hub.exe
~~~

首次构建从 NuGet 获取固定版本的 WebView2 SDK 并验证 SHA-256。离线构建可传入同版本包，例如 `powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -Package .\webview2-1.0.2365.46.nupkg`。保留整个 dist 目录。若 python.exe 不在 PATH 中，可在启动前将 DUALAI_PYTHON 设为解释器的完整路径。

进入“模型与推理”刷新可用模型，分别选择本机账号能使用的模型。Codex 读取本机客户端配置。Antigravity 使用独立用户目录，如提示未登录，请在该环境完成官方授权。不要复制其他配置目录里的密钥。未完成授权时先停止任务。

## 验证与排错

- 开发者安装 Node.js 后可运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\verify.ps1`，完成两组离线测试、前端语法检查、Windows 构建和源码打包。首次构建需访问 NuGet，离线可加 `-Package` 指定本地 SDK 包。
- 加 `-UI` 会用独立数据目录启动隐藏窗口，检查首页、权限和模型面板，截图保存在 build 目录。加 `-Clients` 会连接客户端并检查模型列表与反重力 plan 模式，不发送任务。模型列表可能来自缓存，无法证明推理额度可用。
- 若未找到 Codex，请确认已安装桌面应用或能从 PATH 找到 codex.exe。若未找到反重力，请确认能从 PATH 找到 agy.exe。修改 PATH 后重启应用。
- 客户端会话或权限模式无法确认时，请先检查客户端版本和登录状态。恢复失败任务前先检查已有文件变更，避免重复操作。程序只跳过已记录成功的子任务。
- 程序无法启动时，请检查 Python、WebView2 和完整的 dist 目录。启动日志位于 `%LOCALAPPDATA%\DualAI-Hub\work\desktop\startup-error.txt`，分享前请脱敏。

## 数据与限制

本机数据位于 `%LOCALAPPDATA%\DualAI-Hub`。默认使用“仅聊天”，要写文件请显式授权一个测试目录。已有项目请先做好独立备份。模型请求可能将提示词和文件交给对应服务处理。

本机手动验收覆盖了 C 模式六次发言、测试文件读写与版本恢复、拒绝审批、中断和重启后查看历史。不同客户端版本与账号的行为可能有差异。详见[验收记录](REVIEW.md)。本项目独立开发，与两家客户端的官方产品无隶属关系。
