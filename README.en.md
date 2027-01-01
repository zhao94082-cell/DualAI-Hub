# DualAI Hub

A Windows x64 desktop preview for running Codex and Antigravity together. The interface is in Chinese. [中文说明](README.md)

Pick a lead and a reviewer (A/B), compare independent proposals and objections (C), route work by keywords (D), or assign separate tasks (E). Each turn may consume account quota. Use a fresh chat to reduce shared context.

The project source code is licensed under the [MIT License](LICENSE). [Third-party components and services](THIRD_PARTY.md) remain subject to their own terms. See also the [privacy notes](SECURITY.md) and [acceptance checklist](REVIEW.md) in Chinese.

## Build

![DualAI Hub home screen](preview.png)

Install Windows .NET Framework 4.8 with the x64 C# compiler, WebView2 Runtime, Python 3.12+, Codex with app-server and Antigravity with ACP support. Use your own accounts. From PowerShell in this folder:

~~~powershell
python -B tests/test_hub.py
python -B tests/test_release.py
powershell -ExecutionPolicy Bypass -File .\build.ps1
.\dist\DualAI-Hub.exe
~~~

The build checks a pinned NuGet package against its SHA-256 digest. Keep the entire dist folder. Set DUALAI_PYTHON to the absolute interpreter path if python.exe is unavailable on PATH.

Start in chat mode (仅聊天). Refresh models in 模型与推理. Antigravity uses an isolated profile and may require separate authentication. Keep personal data in %LOCALAPPDATA%\DualAI-Hub private. Prompts and attachments may reach each provider. Permission controls depend on client support. Back up files independently.

This is an unofficial preview. The maintainer tested a live six-response discussion with both clients on one Windows PC, reviewed and restored file changes, denied a command, interrupted a task and checked history after restarting. Installation on a second machine remains unverified.

## Verify

Run `powershell -NoProfile -ExecutionPolicy Bypass -File .\verify.ps1` with Node.js on PATH for both test suites, JavaScript syntax checks, the desktop build and a verified source ZIP. Pass -Package with a local copy of the pinned SDK to avoid downloading it. Add -UI for a hidden desktop smoke test or -Clients for a live protocol handshake. The handshake does not send model prompts. A model list alone does not confirm account access.

Select the first example to fill a draft in mode C. Compare a monthly fee of 100 against 3 per use. The flat fee wins at 34 uses. Pressing Send normally triggers six model calls. For folder selection enable tkinter. PDF text preview optionally uses PyMuPDF. Other core functions use the Python standard library.
