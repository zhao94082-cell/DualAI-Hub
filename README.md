# 双 AI 协作中心 | DualAI Hub

Windows 桌面预览版 · Codex × Antigravity · 中文界面

让两个 AI 各自提出方案，再对照证据找出分歧。也可以指定一方执行、另一方审查，在同一个窗口里查看工具进度、权限请求和文件变更。

[English quick start](README.en.md) · [隐私与权限](SECURITY.md) · [验收清单](REVIEW.md) · [第三方组件](THIRD_PARTY.md)

![协作中心首次启动界面](preview.png)

**当前版本为 Windows x64 源码预览版。** 本机已完成双账号协作实测，跨电脑安装仍待验证。仓库不提供已签名安装包。

项目源码采用 [MIT 许可证](LICENSE)。[第三方组件和服务](THIRD_PARTY.md)遵循各自的许可与服务条款。

## 从源码运行

**同一份源码只需编译一次。** 以后双击 `dist\DualAI-Hub.exe` 即可启动，移动时请保留整个 `dist` 文件夹。

### 1. 准备 Windows 电脑和两个客户端

- 使用 64 位 Windows 10 或 11。程序需要 [.NET Framework 4.8 或 4.8.1](https://learn.microsoft.com/zh-cn/dotnet/framework/install/on-windows-and-server)（含 64 位 C# 编译器）和 [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)。Windows 11 通常已具备这两项。Windows 10 上若有缺失，再按微软说明补装。
- 安装 [64 位 Python 3.12 或更高版本](https://www.python.org/downloads/windows/)。如果安装界面有 **Add python.exe to PATH**，请勾选。基础功能无需运行 `pip install`。文件夹选择需要 tkinter，PDF 文字预览可选用 PyMuPDF。
- 自行安装并登录 [Codex](https://developers.openai.com/codex/cli/) 和 [Antigravity CLI](https://antigravity.google/docs/cli/)。Codex 需支持 `app-server`，Antigravity 需提供支持 `agy acp` 的命令行客户端。项目不附带模型或账号。

### 2. 下载解压，在正确的文件夹打开 PowerShell

打开[预览版下载页](https://github.com/zhao94082-cell/DualAI-Hub/releases/tag/v2.0.0-preview.1)，在 **Assets** 下下载 `DualAI-Hub-2.0-preview-source.zip` 并全部解压。已有源码可跳过下载。

在文件资源管理器中打开能同时看到 **`build.ps1` 和 `app`** 的文件夹。点击顶部地址栏，输入 `powershell` 并按回车。先运行下面这一行检查 Python。

~~~powershell
python --version
~~~

看到 `Python 3.12` 或更高版本后，保持联网，复制并运行下面这一行。若找不到命令或跳到应用商店，请先检查 Python 安装和 PATH，重新打开 PowerShell 再试。

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
~~~

### 3. 启动并验证

看到 `Built` 和程序路径后，打开 `dist` 文件夹，双击 **`DualAI-Hub.exe`**。进入「模型与推理」，刷新并选择两边的模型。如果两边都已登录，直接跳到下方「第一次试用」。

### 如果 Antigravity 仍提示未登录

协作中心为 Antigravity 使用独立的用户目录。**仅在出现登录提示时**，先退出协作中心，再在刚才的 PowerShell 中一次性粘贴并运行整段命令。它会在子进程中调用[官方登录命令](https://antigravity.google/docs/cli/reference/)，不会更改当前窗口的用户目录。

~~~powershell
powershell.exe -NoProfile -Command {
    $ErrorActionPreference = 'Stop'
    $agy = "$env:USERPROFILE\AppData\Local\agy\bin\agy.exe"
    if (-not (Test-Path -LiteralPath $agy)) {
        $agy = (Get-Command agy.exe -CommandType Application).Source
    }
    $env:USERPROFILE = "$env:LOCALAPPDATA\DualAI-Hub\work\desktop\antigravity"
    $env:HOME = $env:USERPROFILE
    & $agy login
}
~~~

按提示在浏览器完成登录，回到终端确认成功后，重新打开协作中心并刷新模型。若找不到 `agy.exe`，请确认已安装 Antigravity CLI，且其所在目录已加入 PATH。不要复制其他目录中的密钥或登录文件。

## 第一次试用

1. 确认「模型与推理」中两边都能获取模型列表。若 Codex 提示未检测到登录账号，请先在客户端检查登录状态。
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

## 验证与排错

- 如果 Python 不在 PATH 中，也可将用户环境变量 `DUALAI_PYTHON` 设为 `python.exe` 的完整路径，再重启应用。
- 首次构建会从 NuGet 下载固定版本的 WebView2 SDK 并校验 SHA-256。离线构建可运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -Package .\webview2-1.0.2365.46.nupkg`，请先将对应的包放在源码目录中。
- 开发者安装 Node.js 后可运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\verify.ps1`，完成两组离线测试、前端语法检查、Windows 构建和源码打包。首次构建需访问 NuGet，离线可加 `-Package` 指定本地 SDK 包。
- 加 `-UI` 会用独立数据目录启动隐藏窗口，检查首页、权限和模型面板，截图保存在 build 目录。加 `-Clients` 会连接客户端并检查模型列表与反重力 plan 模式，不发送任务。模型列表可能来自缓存，无法证明推理额度可用。
- 若未找到 Codex，请确认已安装桌面应用或能从 PATH 找到 codex.exe。若未找到反重力，请确认能从 PATH 找到 agy.exe。修改 PATH 后重启应用。
- 客户端会话或权限模式无法确认时，请先检查客户端版本和登录状态。恢复失败任务前先检查已有文件变更，避免重复操作。程序只跳过已记录成功的子任务。
- 程序无法启动时，请检查 Python、WebView2 和完整的 dist 目录。启动日志位于 `%LOCALAPPDATA%\DualAI-Hub\work\desktop\startup-error.txt`，分享前请脱敏。

## 数据与限制

本机数据位于 `%LOCALAPPDATA%\DualAI-Hub`。默认使用“仅聊天”，要写文件请显式授权一个测试目录。已有项目请先做好独立备份。模型请求可能将提示词和文件交给对应服务处理。

本机手动验收覆盖了 C 模式六次发言、测试文件读写与版本恢复、拒绝审批、中断和重启后查看历史。不同客户端版本与账号的行为可能有差异。详见[验收记录](REVIEW.md)。本项目独立开发，与两家客户端的官方产品无隶属关系。
