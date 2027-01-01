# 第三方组件与来源

本项目的源码包只收录应用源文件、测试、构建工具、说明和界面截图。安装运行环境和客户端时，请查阅各自提供方的许可与服务条款。以下列出候选版使用的组件和获取方式。

| 组件 | 用途 | 获取与分发 |
| --- | --- | --- |
| [Microsoft.Web.WebView2 1.0.2365.46](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.2365.46) | 嵌入桌面界面 | 构建时从 NuGet 获取。使用包内的 Core、WinForms 与 x64 Loader 三项 DLL，仅写入本地 dist。 |
| [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) 和 [.NET Framework](https://dotnet.microsoft.com/download/dotnet-framework) | Windows 桌面宿主 | 由用户安装。构建使用 .NET Framework 4.8 的 C# 编译器。 |
| [Python](https://www.python.org/) | 后端、测试和打包 | 需要 x64 Python 3.12 或更高版本。选择工作目录需要 tkinter。 |
| [PyMuPDF](https://pypi.org/project/PyMuPDF/) | 可选的 PDF 文字预览 | 环境已有该模块时尝试读取前 40 页。未附带、未自动安装。使用前请单独核对该组件的许可条件。 |
| [Node.js](https://nodejs.org/) | 开发者检查前端语法 | 不随应用分发，运行桌面版无需 Node.js。 |
| Codex 与 Antigravity | 通过本机进程的标准输入输出连接两个服务 | 用户分别安装、授权并承担额度消耗。未包含客户端、模型、授权数据或商标许可。 |

构建时核对的 NuGet 文件 SHA-256 为 `1B0146D842344B8462520FB38AD8EFF46E52031C19B955376C227BEC619FAEFD`。升级 SDK 时需要复核来源、版本、校验值和桌面测试结果。本清单只对应源码预览版。分发可执行文件或安装包之前需另行核对各组件的再分发条件。

The source archive excludes SDK packages, binaries, model clients, accounts and credentials. The Windows build extracts the three WebView2 libraries locally. Review the upstream terms before distributing binaries. PyMuPDF is optional and supplied by the user.
