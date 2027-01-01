# DualAI Hub

A Windows x64 desktop preview for running Codex and Antigravity together. The interface is in Chinese. [中文说明](README.md)

Pick a lead and a reviewer (A/B), compare independent proposals and objections (C), route work by keywords (D), or assign separate tasks (E). Each turn may consume account quota. Use a fresh chat to reduce shared context.

The project source code is licensed under the [MIT License](LICENSE). [Third-party components and services](THIRD_PARTY.md) remain subject to their own terms. See also the [privacy notes](SECURITY.md) and [acceptance checklist](REVIEW.md) in Chinese.

## Build

![DualAI Hub home screen](preview.png)

**Build once per source version.** For subsequent launches, double-click `dist\DualAI-Hub.exe`. Keep the whole `dist` folder together.

### 1. Prepare your PC

- Use Windows 10 or 11 x64 with [.NET Framework 4.8 or 4.8.1](https://learn.microsoft.com/en-us/dotnet/framework/install/on-windows-and-server) (including the x64 C# compiler) and [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/). Windows 11 normally includes both. On Windows 10, install any missing components.
- Install [64-bit Python 3.12 or later](https://www.python.org/downloads/windows/). Select **Add python.exe to PATH** if the installer offers it. Core features need no pip packages. Folder selection requires tkinter. PDF text preview optionally uses PyMuPDF.
- Install [Codex](https://developers.openai.com/codex/cli/) and [Antigravity CLI](https://antigravity.google/docs/cli/), then sign in with your own accounts. Codex must support `app-server` and Antigravity CLI must support `agy acp`.

### 2. Download and build

If you do not already have the source, expand **Assets** on the [preview release page](https://github.com/zhao94082-cell/DualAI-Hub/releases/tag/v2.0.0-preview.1), download `DualAI-Hub-2.0-preview-source.zip` and extract it.

In File Explorer, open the folder containing both **`build.ps1` and `app`**. Click the address bar, type `powershell` and press Enter. Check your Python version first.

~~~powershell
python --version
~~~

If you see `Python 3.12` or later, run the following command with an internet connection. If the command is missing or opens the Microsoft Store, check your installation and PATH, then reopen PowerShell.

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
~~~

### 3. Launch and test

When you see `Built` followed by the program path, open `dist` and double-click **`DualAI-Hub.exe`**. Refresh and select both models in **模型与推理**. Stay in **仅聊天** (chat only), select **比较两种计费方案** and press **发送** (Send). This starts a six-response discussion in mode C. The flat fee of 100 beats 3 per use at 34 uses. Model calls may consume quota.

### If Antigravity asks you to sign in again

DualAI Hub uses a separate Antigravity profile. **Only if prompted**, close the hub and paste the entire block into PowerShell. It runs the [official sign-in command](https://antigravity.google/docs/cli/reference/) in a child process and leaves your current shell’s profile unchanged.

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

Follow the browser prompts, confirm success in the terminal, reopen the hub and refresh the models. If `agy.exe` cannot be found, install Antigravity CLI and add its directory to PATH. Do not copy credentials between profiles.

## Privacy and limitations

Keep personal data in `%LOCALAPPDATA%\DualAI-Hub` private. Prompts and attachments may reach each provider. Permission controls depend on client support. Back up files independently.

This is an unofficial preview. The maintainer tested a live six-response discussion with both clients on one Windows PC, reviewed and restored file changes, denied a command, interrupted a task and checked history after restarting. Installation on a second machine remains unverified.

## Verify

The first build fetches a pinned WebView2 SDK from NuGet and checks its SHA-256 digest. If Python is unavailable on PATH, set the Windows user environment variable `DUALAI_PYTHON` to the full path of `python.exe` and restart the app.

Run `powershell -NoProfile -ExecutionPolicy Bypass -File .\verify.ps1` with Node.js on PATH for both test suites, JavaScript syntax checks, the desktop build and a verified source ZIP. Pass -Package with a local copy of the pinned SDK to avoid downloading it. Add -UI for a hidden desktop smoke test or -Clients for a live protocol handshake. The handshake does not send model prompts. A model list alone does not confirm account access.
