# -*- coding: utf-8 -*-
"""Central configuration, binary discovery, local storage rules, and safe skill sync."""
from __future__ import annotations
import datetime, json, os, re, shutil, subprocess as sp, uuid
from pathlib import Path

import sys
_default = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'DualAI-Hub'
ROOT = Path(os.environ.get('DUALAI_DATA') or _default).resolve()
ROOT.mkdir(parents=True, exist_ok=True)

def ensure_dir(p: Path) -> Path:
    p = Path(p)
    if not p.is_absolute():
        raise ValueError('目录必须为绝对路径')
    p.mkdir(parents=True, exist_ok=True)
    return p

def root_dir(*parts: str) -> Path:
    p = ROOT.joinpath(*parts).resolve()
    if not p.is_relative_to(ROOT):
        raise ValueError('内部路径超出数据目录')
    p.mkdir(parents=True, exist_ok=True)
    return p

WORK = root_dir('work', 'desktop')
TMP_DIR = root_dir('work', 'desktop', 'tmp')
V2_WORK = root_dir('work', 'desktop', 'v2')
V2_LOGS = root_dir('work', 'desktop', 'v2', 'logs')
CHAT_EMPTY_DIR = root_dir('work', 'desktop', 'v2', 'chat_sandbox')
AGY_HOME = root_dir('work', 'desktop', 'antigravity')
CHATS_DIR = root_dir('chats')
RUNS_DIR = ROOT / 'runs'
OUT_CHATS = root_dir('outputs', 'chats')
DEFAULT_PROJECT = root_dir('outputs', '文件工作区')
BACKUPS_DIR = root_dir('work', 'desktop', '文件备份')
V2_BACKUPS_DIR = root_dir('work', 'desktop', '文件备份', 'v2')
MODEL_CATALOG = WORK / 'model-catalog.json'
V2_SETTINGS_PATH = WORK / 'v2-settings.json'
AUDIT_LOG_PATH = V2_LOGS / 'permission-audit.jsonl'

for _k in ('TEMP', 'TMP', 'TMPDIR'):
    os.environ[_k] = str(TMP_DIR)

COD = 'Codex'
AG = 'Antigravity'

def now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')

def uid(n: int = 14) -> str:
    return uuid.uuid4().hex[:n]

def pack(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))

def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{uid(10)}.part')
    with tmp.open('x', encoding='utf8') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

def load_legacy_settings() -> dict:
    p = ROOT / 'settings.json'
    if p.is_file():
        try:
            return json.loads(p.read_text('utf-8-sig'))
        except Exception:
            pass
    return {'antigravityModel': '', 'timeoutSeconds': 300, 'codexPath': ''}

def load_v2_settings() -> dict:
    legacy = load_legacy_settings()
    base = {
        'version': '2.0',
        'codexModel': '',
        'codexEffort': 'high',
        'agyModel': legacy.get('antigravityModel') or '',
        'agyThought': 'high',
        'timeoutSeconds': 0,  # 0 = 无应用层固定超时
        'maxAutoTurns': 12,
        'sharedMemory': '',
        'permissions': None,
    }
    if V2_SETTINGS_PATH.is_file():
        try:
            saved = json.loads(V2_SETTINGS_PATH.read_text('utf-8-sig'))
            if isinstance(saved, dict):
                base.update(saved)
        except Exception:
            pass
    return base

def save_v2_settings(data: dict) -> None:
    atomic_write(V2_SETTINGS_PATH, json.dumps(data, ensure_ascii=False, indent=2))

def detect_codex_exe() -> Path | None:
    """Dynamically detect Codex CLI without hardcoding a versioned WindowsApps path."""
    # 1. AppxPackage query (works across Codex Desktop auto-updates)
    try:
        r = sp.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
             "(Get-AppxPackage OpenAI.Codex -ErrorAction SilentlyContinue | Select-Object -First 1).InstallLocation"],
            capture_output=True, timeout=12, creationflags=sp.CREATE_NO_WINDOW
        )
        loc = r.stdout.decode(errors='ignore').strip()
        if loc:
            cand = Path(loc) / 'app' / 'resources' / 'codex.exe'
            if cand.is_file():
                return cand
    except Exception:
        pass
    # 2. PATH lookup
    found = shutil.which('codex')
    if found and Path(found).is_file():
        return Path(found)
    # 3. Cached plugin appserver copy under ~/.codex
    cand2 = Path.home() / '.codex' / 'plugins' / '.plugin-appserver' / 'codex.exe'
    if cand2.is_file():
        return cand2
    # 4. Fallback to settings.json only if still present
    legacy = load_legacy_settings()
    cp = legacy.get('codexPath', '')
    if cp and Path(cp).is_file():
        return Path(cp)
    return None

def detect_agy_exe() -> Path | None:
    cand = Path.home() / 'AppData' / 'Local' / 'agy' / 'bin' / 'agy.exe'
    if cand.is_file():
        return cand
    found = shutil.which('agy')
    if found and Path(found).is_file():
        return Path(found)
    return None

def detect_runtime_bins() -> dict:
    py = Path(sys.executable)
    node = Path(shutil.which('node') or '')
    rscript = shutil.which('Rscript') or ''
    git = shutil.which('git') or ''
    return {
        'codex': str(detect_codex_exe() or ''),
        'agy': str(detect_agy_exe() or ''),
        'python': str(py) if py.is_file() else (shutil.which('python') or ''),
        'node': str(node) if node.is_file() else (shutil.which('node') or ''),
        'rscript': rscript,
        'git': git,
    }

def sync_agy_safe_customizations() -> dict:
    """The preview does not copy user rules, credentials or skills across clients."""
    return {'skills': [], 'rules': []}

def agy_env(extra: dict | None = None) -> dict:
    env = os.environ.copy()
    env['HOME'] = str(AGY_HOME)
    env['USERPROFILE'] = str(AGY_HOME)
    env['NO_COLOR'] = '1'
    env['PYTHONUTF8'] = '1'
    for k in ('TEMP', 'TMP', 'TMPDIR'):
        env[k] = str(TMP_DIR)
    if extra:
        env.update(extra)
    return env

def codex_env(extra: dict | None = None) -> dict:
    env = os.environ.copy()
    env['PYTHONUTF8'] = '1'
    for k in ('TEMP', 'TMP', 'TMPDIR'):
        env[k] = str(TMP_DIR)
    if extra:
        env.update(extra)
    return env
