# -*- coding: utf-8 -*-
"""Unified capability discovery, model catalog (with reasoning/thought levels),
and transparent client-difference reporting."""
from __future__ import annotations
import json, re
from pathlib import Path
import config_store as cfg
import protocols as proto

MODEL_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$')


def valid_model_id(k: str) -> bool:
    return isinstance(k, str) and bool(MODEL_ID_RE.fullmatch(k))


def build_model_catalog(codex_client: proto.CodexAppServerClient, agy_client: proto.AgyAcpClient,
                        refresh: bool = False, cwd: str | None = None) -> dict:
    """Returns unified model lists, display names, reasoning/thought options, and availability."""
    work_cwd = cwd or str(cfg.DEFAULT_PROJECT)
    try:
        cache = json.loads(cfg.MODEL_CATALOG.read_text('utf8'))
        if not isinstance(cache, dict):
            cache = {}
    except Exception:
        cache = {}

    codex_models: list[str] = []
    codex_efforts: dict[str, list[str]] = {}
    codex_names: dict[str, str] = {}
    agy_models: list[str] = []
    agy_thoughts: list[str] = ['low', 'medium', 'high', 'xhigh']
    agy_names: dict[str, str] = {}
    live = {'codex': False, 'agy': False}
    codex_account = None
    updated = cache.get('updated', '')

    # Fast local Codex models cache read first
    try:
        raw = json.loads((Path.home() / '.codex' / 'models_cache.json').read_text('utf-8-sig'))
        for m in raw.get('models', []):
            slug = m.get('slug') or m.get('id')
            if m.get('visibility') == 'list' and valid_model_id(slug):
                codex_models.append(slug)
                codex_names[slug] = m.get('display_name') or slug
                effs = [e.get('effort') for e in (m.get('supported_reasoning_levels') or []) if isinstance(e, dict) and e.get('effort')]
                if effs:
                    codex_efforts[slug] = effs
    except Exception:
        pass

    if refresh:
        # 1. Live Codex App Server model/list
        try:
            codex_client.ensure_connected()
            assert codex_client.rpc
            try:
                account = codex_client.rpc.call('account/read', {'refreshToken': False}, timeout=8)
                if isinstance(account, dict) and 'account' in account:
                    codex_account = bool(account['account'])
            except Exception:
                pass
            ml = codex_client.rpc.call('model/list', {}, timeout=25)
            data = ml.get('data', []) if isinstance(ml, dict) else []
            if data:
                codex_models = []
                codex_names = {}
                codex_efforts = {}
                for m in data:
                    mid = m.get('id') or m.get('model')
                    if valid_model_id(mid):
                        codex_models.append(mid)
                        codex_names[mid] = m.get('displayName') or mid
                        effs = [e.get('reasoningEffort') for e in (m.get('supportedReasoningEfforts') or []) if isinstance(e, dict) and e.get('reasoningEffort')]
                        if effs:
                            codex_efforts[mid] = effs
        except Exception:
            pass

        else:
            live['codex'] = bool(data and codex_models)

        # 2. Live Antigravity ACP models & configOptions
        try:
            caps = agy_client.list_capabilities(work_cwd)
            avail = (caps.get('models') or {}).get('availableModels') or []
            if avail:
                for m in avail:
                    mid = m.get('modelId') or m.get('id')
                    if valid_model_id(mid):
                        agy_models.append(mid)
                        agy_names[mid] = m.get('name') or mid
            for opt in (caps.get('configOptions') or []):
                if opt.get('id') == 'model' and not agy_models:
                    for item in opt.get('options') or []:
                        mid = item.get('value')
                        if valid_model_id(mid):
                            agy_models.append(mid)
                            agy_names[mid] = item.get('name') or mid
                if opt.get('id') == 'thought_level':
                    tvals = [o.get('value') for o in opt.get('options', []) if o.get('value')]
                    if tvals:
                        agy_thoughts = tvals
            live['agy'] = bool(agy_models)
        except Exception:
            pass

        if any(live.values()):
            updated = cfg.now_iso()
            cfg.atomic_write(cfg.MODEL_CATALOG, cfg.pack({
                'codex': codex_names or cache.get('codex', {}),
                'codexEfforts': codex_efforts or cache.get('codexEfforts', {}),
                'agy': agy_names or cache.get('agy', {}),
                'agyThoughts': agy_thoughts,
                'updated': updated or cfg.now_iso(),
            }))

    if not codex_models:
        c_cached = cache.get('codex', {})
        if isinstance(c_cached, dict):
            codex_models = list(c_cached.keys())
            codex_names = c_cached
    if not codex_efforts:
        codex_efforts = cache.get('codexEfforts', {}) if isinstance(cache.get('codexEfforts'), dict) else {}
    if not agy_models:
        a_cached = cache.get('agy', {})
        if isinstance(a_cached, dict) and a_cached:
            agy_models = list(a_cached.keys())
            agy_names = a_cached
        else:
            default_ag = cfg.load_v2_settings().get('agyModel') or ''
            agy_models = [default_ag] if default_ag else []
            agy_names = {default_ag: default_ag}
    if cache.get('agyThoughts') and not refresh:
        agy_thoughts = cache['agyThoughts']

    return {
        'codex': codex_models,
        'codexEfforts': codex_efforts,
        'agy': agy_models,
        'agyThoughts': agy_thoughts,
        'names': {**codex_names, **agy_names},
        'updated': updated,
        'live': live,
        'codexAccount': codex_account,
        'failed': refresh and not all(live.values()),
        'available': [bool(cfg.detect_codex_exe()), bool(cfg.detect_agy_exe())],
    }


def collect_capabilities_report(codex_client: proto.CodexAppServerClient, agy_client: proto.AgyAcpClient,
                                cwd: str) -> dict:
    """Live capability & tool ecosystem snapshot for the Tools/Capabilities panel."""
    sync_info = cfg.sync_agy_safe_customizations()
    bins = cfg.detect_runtime_bins()

    codex_report: dict = {
        'protocol': 'Codex App Server (JSON-RPC stdio)',
        'connected': False,
        'exe': bins['codex'],
        'nativeTools': ['文件读写与补丁编辑', 'PowerShell/终端命令执行', 'Python/Node 代码运行', '原生图片输入', '联网搜索', '子智能体协作', '官方插件与 Skills'],
        'skills': [],
        'mcpServers': [],
        'plugins': [],
        'apps': [],
        'sandbox': {},
        'error': '',
    }
    try:
        c = codex_client.list_capabilities(cwd)
        codex_report['connected'] = True
        codex_report['skills'] = [
            {'name': s.get('name', ''), 'desc': (s.get('description') or '')[:140], 'scope': s.get('scope', ''), 'enabled': bool(s.get('enabled', True)), 'pluginId': s.get('pluginId') or ''}
            for s in c.get('skills', [])
        ]
        codex_report['mcpServers'] = [
            {'name': m.get('name', ''), 'status': m.get('authStatus') or 'ready', 'url': m.get('httpUrl') or '', 'pluginId': m.get('pluginId') or ''}
            for m in c.get('mcpServers', [])
        ]
        codex_report['plugins'] = [
            {'id': p.get('id', ''), 'name': p.get('name', ''), 'enabled': bool(p.get('enabled', False))}
            for p in c.get('plugins', []) if p.get('installed')
        ]
        codex_report['apps'] = [
            {'id': a.get('id', ''), 'name': a.get('runtimeName', ''), 'enabled': bool(a.get('enabled')), 'callable': bool(a.get('callable'))}
            for a in c.get('apps', [])
        ]
        codex_report['sandbox'] = c.get('sandbox') or {}
    except Exception as ex:
        codex_report['error'] = str(ex)[:260]

    agy_report: dict = {
        'protocol': 'Antigravity ACP (JSON-RPC stdio)',
        'connected': False,
        'exe': bins['agy'],
        'dataDir': str(cfg.AGY_HOME),
        'nativeTools': ['文件读写与精确编辑', 'PowerShell/终端命令执行', 'Python/Node 代码运行', '原生图片直传识别', '联网搜索', '子智能体与规划模式'],
        'skills': [],
        'mcpServers': [],
        'modes': [],
        'promptCapabilities': {},
        'syncedSkills': sync_info['skills'],
        'syncedRules': sync_info['rules'],
        'error': '',
    }
    try:
        a = agy_client.list_capabilities(cwd)
        agy_report['connected'] = True
        agy_report['agentInfo'] = a.get('agentInfo') or {}
        agy_report['promptCapabilities'] = (a.get('agentCapabilities') or {}).get('promptCapabilities') or {}
        agy_report['modes'] = (a.get('modes') or {}).get('availableModes') or []
        agy_report['skills'] = [
            {'name': s.get('name', ''), 'scope': s.get('scope', ''), 'enabled': True, 'path': s.get('path', '')}
            for s in a.get('skills', [])
        ]
        agy_report['mcpServers'] = a.get('mcpServers') or []
    except Exception as ex:
        agy_report['error'] = str(ex)[:260]

    # Honest list of client-exclusive differences & extra auth notes
    differences = [
        {'item': 'Codex 桌面端 Computer Use / 桌面 GUI 接管', 'status': '需额外授权或仅独立客户端完整支持', 'detail': '协作中心内可通过 MCP 发现，但屏幕 GUI 接管受 Windows 管道与独立桌面宿主限制。'},
        {'item': 'Antigravity 独立客户端 Google 插件 OAuth (gcalendar/gslides)', 'status': '使用独立配置目录', 'detail': '请在独立目录完成客户端授权。不会自动复制凭据、Skills 和规则。'},
        {'item': 'Antigravity 内置可视化浏览器侧边栏', 'status': '独立客户端专有 UI', 'detail': 'ACP 模式支持联网搜索与命令行工具，但不直接内嵌 Antigravity IDE 专属侧边栏浏览器视图。'},
        {'item': 'R 语言运行环境', 'status': '可用' if bins['rscript'] else '本机未检测到 Rscript', 'detail': bins['rscript'] or '本机 PATH 及常见路径未发现 Rscript.exe；安装 R 后即可在自主模式下运行。'},
    ]

    return {
        'codex': codex_report,
        'agy': agy_report,
        'runtimes': bins,
        'differences': differences,
        'updated': cfg.now_iso(),
    }
