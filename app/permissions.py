# -*- coding: utf-8 -*-
"""Full 4-mode + 18-item permission matrix, risk detector, and interactive approval queue."""
from __future__ import annotations
import json, re, threading, time
from pathlib import Path
from typing import Callable
import config_store as cfg

# 18 permission items with honest support level metadata.
PERMISSION_ITEMS = [
    {'id': 'file_read',       'label': '文件读取',             'group': '文件与目录', 'codexSupport': 'native',  'agySupport': 'native',  'note': '授权项目内读取；仅聊天模式下通过空目录隔离'},
    {'id': 'file_create',     'label': '文件创建',             'group': '文件与目录', 'codexSupport': 'native',  'agySupport': 'native',  'note': '通过沙箱与审批回调实时控制'},
    {'id': 'file_modify',     'label': '文件修改',             'group': '文件与目录', 'codexSupport': 'native',  'agySupport': 'native',  'note': '修改前自动生成内容备份与差异对比'},
    {'id': 'file_delete',     'label': '文件删除',             'group': '文件与目录', 'codexSupport': 'guarded', 'agySupport': 'native',  'note': '对客户端提交的删除请求进行审批'},
    {'id': 'file_move',       'label': '文件移动和重命名',     'group': '文件与目录', 'codexSupport': 'guarded', 'agySupport': 'native',  'note': '通过命令检测与审批回调控制'},
    {'id': 'outside_dir',     'label': '工作目录之外的访问',   'group': '文件与目录', 'codexSupport': 'native',  'agySupport': 'native',  'note': '项目外路径访问触发弹窗审批或拒绝'},
    {'id': 'shell_exec',      'label': 'PowerShell 和终端命令','group': '程序与执行', 'codexSupport': 'native',  'agySupport': 'native',  'note': 'Codex 通过 sandbox+审批控制，AGY 通过 ACP 权限控制'},
    {'id': 'runtime_exec',    'label': 'Python / R / Node 执行','group': '程序与执行', 'codexSupport': 'native',  'agySupport': 'native',  'note': '执行本地脚本、数据分析与绘图程序'},
    {'id': 'install_deps',    'label': '安装第三方依赖',       'group': '程序与执行', 'codexSupport': 'guarded', 'agySupport': 'guarded', 'note': '识别 pip/npm/winget/choco 等安装命令并分级管控'},
    {'id': 'web_search',      'label': '联网搜索',             'group': '网络与外部', 'codexSupport': 'native',  'agySupport': 'native',  'note': '控制沙箱网络访问与内置搜索工具'},
    {'id': 'web_download',    'label': '下载文件',             'group': '网络与外部', 'codexSupport': 'guarded', 'agySupport': 'guarded', 'note': '识别 curl/wget/Invoke-WebRequest 等下载操作'},
    {'id': 'browser_ops',     'label': '浏览器操作',           'group': '网络与外部', 'codexSupport': 'partial', 'agySupport': 'partial', 'note': '依赖各自内置浏览器能力或 MCP，受客户端连接状态限制'},
    {'id': 'skills_invoke',   'label': '本地 Skills 调用',     'group': '工具生态',   'codexSupport': 'native',  'agySupport': 'native',  'note': '使用各自配置中的 Skills，不在客户端之间同步'},
    {'id': 'mcp_invoke',      'label': 'MCP 工具调用',         'group': '工具生态',   'codexSupport': 'native',  'agySupport': 'partial', 'note': 'Codex 通过 App Server 原生支持；AGY 取决于 本地隔离配置'},
    {'id': 'subagent_invoke', 'label': '子智能体调用',         'group': '工具生态',   'codexSupport': 'native',  'agySupport': 'native',  'note': '允许原生自主拆分子任务（禁用时仅在策略提示中限制）'},
    {'id': 'git_ops',         'label': 'Git 操作',             'group': '工具生态',   'codexSupport': 'guarded', 'agySupport': 'guarded', 'note': '区分只读 git status/diff 与 push/reset 等变更命令'},
    {'id': 'system_settings', 'label': '系统设置修改',         'group': '系统安全',   'codexSupport': 'guarded', 'agySupport': 'guarded', 'note': '检查客户端提交的注册表、服务和防火墙变更请求'},
    {'id': 'clipboard_apps',  'label': '剪贴板和其他外部应用', 'group': '系统安全',   'codexSupport': 'partial', 'agySupport': 'partial', 'note': '通过命令拦截与高危审批保护；桌面原生 GUI 自动化受客户端限制'},
]

PERMISSION_IDS = [x['id'] for x in PERMISSION_ITEMS]
VALID_VALUES = ('allow', 'ask', 'deny')
VALID_MODES = ('chat', 'project_rw', 'autonomous', 'custom')

def preset_matrix(mode: str) -> dict[str, str]:
    if mode == 'chat':
        return {k: 'deny' for k in PERMISSION_IDS}
    if mode == 'project_rw':
        m = {k: 'deny' for k in PERMISSION_IDS}
        m.update({
            'file_read': 'allow',
            'file_create': 'allow',
            'file_modify': 'allow',
            'file_delete': 'ask',
            'file_move': 'ask',
            'outside_dir': 'deny',
            'skills_invoke': 'allow',
        })
        return m
    # Default: autonomous (模式三：自主工作)
    return {
        'file_read': 'allow',
        'file_create': 'allow',
        'file_modify': 'allow',
        'file_delete': 'ask',
        'file_move': 'allow',
        'outside_dir': 'ask',
        'shell_exec': 'allow',
        'runtime_exec': 'allow',
        'install_deps': 'ask',
        'web_search': 'allow',
        'web_download': 'ask',
        'browser_ops': 'ask',
        'skills_invoke': 'allow',
        'mcp_invoke': 'allow',
        'subagent_invoke': 'allow',
        'git_ops': 'allow',
        'system_settings': 'ask',
        'clipboard_apps': 'ask',
    }

def default_permission_config() -> dict:
    return {
        'unified': True,
        'mode': 'chat',
        'rules': preset_matrix('chat'),
        'codex': {'mode': 'chat', 'rules': preset_matrix('chat')},
        'agy': {'mode': 'chat', 'rules': preset_matrix('chat')},
    }

def normalize_permission_config(raw: dict | None) -> dict:
    base = default_permission_config()
    if not isinstance(raw, dict):
        return base
    base['unified'] = bool(raw.get('unified', True))
    mode = raw.get('mode', 'chat')
    base['mode'] = mode if mode in VALID_MODES else 'chat'
    def norm_rules(m, r):
        out = preset_matrix(m if m != 'custom' else 'chat')
        if isinstance(r, dict):
            for k in PERMISSION_IDS:
                if r.get(k) in VALID_VALUES:
                    out[k] = r[k]
        return out
    base['rules'] = norm_rules(base['mode'], raw.get('rules'))
    for side in ('codex', 'agy'):
        sub = raw.get(side) if isinstance(raw.get(side), dict) else {}
        sm = sub.get('mode', base['mode'])
        sm = sm if sm in VALID_MODES else base['mode']
        base[side] = {'mode': sm, 'rules': norm_rules(sm, sub.get('rules'))}
    return base

def effective_profile(perm_cfg: dict, who: str) -> tuple[str, dict[str, str]]:
    pc = normalize_permission_config(perm_cfg)
    profile = pc if pc['unified'] else pc['codex' if who == cfg.COD else 'agy']
    mode = profile['mode']
    rules = preset_matrix(mode) if mode != 'custom' else profile['rules']
    # Project writes, snapshots and command execution can all imply file reads.
    if mode == 'custom' and rules.get('file_read') == 'deny':
        return 'chat', preset_matrix('chat')
    return mode, rules


# High-impact pattern classification
SENSITIVE_PATH_RE = re.compile(
    r'(?i)(?:C:\\Windows|C:\\Program Files|AppData\\Roaming|AppData\\Local\\Google\\Chrome|'
    r'\.ssh|\.aws|\.codex\\auth|\.gemini\\.*auth|System32|HKLM:|HKCU:|\\Registry)'
)
SYSTEM_CONFIG_RE = re.compile(
    r'(?i)\b(reg\s+add|reg\s+delete|Set-ItemProperty|sc\.exe|netsh|bcdedit|schtasks|'
    r'Set-ExecutionPolicy|Add-MpPreference|Set-MpPreference|Stop-Service|Disable-|'
    r'winget\s+install|choco\s+install|msiexec)\b'
)
DELETE_CMD_RE = re.compile(
    r'(?i)\b(Remove-Item|rm\s+-|del\s+|erase\s+|rmdir|rd\s+/s|Clear-Content|Format-Volume|git\s+clean|git\s+reset\s+--hard)\b'
)
MOVE_CMD_RE = re.compile(r'(?i)\b(Move-Item|Rename-Item|mv\s+|ren\s+|rename\s+)\b')
INSTALL_CMD_RE = re.compile(
    r'(?i)\b(pip\s+install|pip3\s+install|python\s+-m\s+pip\s+install|uv\s+pip\s+install|'
    r'npm\s+install|npm\s+i\b|pnpm\s+add|yarn\s+add|conda\s+install|Rscript\s+.*install\.packages)\b'
)
DOWNLOAD_CMD_RE = re.compile(r'(?i)\b(Invoke-WebRequest|Invoke-RestMethod|curl\b|wget\b|Start-BitsTransfer)\b')
RUNTIME_CMD_RE = re.compile(r'(?i)\b(python|python3|py\.exe|node|node\.exe|Rscript|npm\s+run|pytest)\b')
GIT_WRITE_RE = re.compile(r'(?i)\bgit\s+(push|reset|rebase|checkout|clean|branch\s+-[dD]|tag\s+-d|commit|merge)\b')
GIT_ANY_RE = re.compile(r'(?i)\bgit\b')
CLIPBOARD_EXT_RE = re.compile(r'(?i)\b(Set-Clipboard|Get-Clipboard|clip\.exe|Start-Process|outlook|mailto:|Send-MailMessage)\b')

def is_inside_project(path_str: str, project_dir: str) -> bool:
    if not path_str or not project_dir:
        return True
    try:
        p = Path(path_str).resolve()
        root = Path(project_dir).resolve()
        return p == root or p.is_relative_to(root)
    except Exception:
        return False

def classify_operation(who: str, kind: str, command: str = '', paths: list[str] | None = None,
                       tool_name: str = '', project_dir: str = '') -> dict:
    """Classify an incoming protocol approval request into permission IDs and impact metadata."""
    paths = [p for p in (paths or []) if p]
    cmd = command or ''
    tname = (tool_name or '').lower()
    reasons = []
    perm_ids = []
    high_impact = False

    # Check paths first
    for p in paths:
        if SENSITIVE_PATH_RE.search(p):
            perm_ids.append('outside_dir')
            perm_ids.append('system_settings')
            reasons.append(f'涉及敏感系统或账号目录：{p}')
            high_impact = True
        elif project_dir and not is_inside_project(p, project_dir):
            # Allow temporary dir under DATA_ROOT\work\desktop\tmp
            if not is_inside_project(p, str(cfg.TMP_DIR)):
                perm_ids.append('outside_dir')
                reasons.append(f'访问授权项目之外的路径：{p}')
                high_impact = True

    if kind in ('file_change', 'edit', 'write_file', 'replace_file_content'):
        if 'delete' in tname or 'remove' in tname:
            perm_ids.append('file_delete')
            reasons.append('删除文件操作')
            high_impact = True
        elif 'move' in tname or 'rename' in tname:
            perm_ids.append('file_move')
        else:
            perm_ids.append('file_modify')
            perm_ids.append('file_create')
    elif kind in ('read', 'read_file', 'search'):
        perm_ids.append('file_read')
    elif kind in ('mcp', 'mcp_elicitation'):
        perm_ids.append('mcp_invoke')
        reasons.append('调用外部 MCP 服务或工具')
    elif kind in ('browser', 'computer_use'):
        perm_ids.append('browser_ops')
        reasons.append('操作浏览器或外部桌面界面')
        high_impact = True
    elif kind in ('permissions',):
        perm_ids.append('outside_dir')
        reasons.append('请求额外沙箱权限（目录或网络扩展）')
        high_impact = True
    elif kind in ('command', 'execute', 'run_command') or cmd:
        if SYSTEM_CONFIG_RE.search(cmd):
            perm_ids.append('system_settings')
            reasons.append('涉及系统配置、注册表或系统级软件安装')
            high_impact = True
        if DELETE_CMD_RE.search(cmd):
            perm_ids.append('file_delete')
            reasons.append('命令包含文件删除或破坏性清理操作')
            high_impact = True
        if MOVE_CMD_RE.search(cmd):
            perm_ids.append('file_move')
        if INSTALL_CMD_RE.search(cmd):
            perm_ids.append('install_deps')
            reasons.append('安装第三方软件包或依赖')
            high_impact = True
        if DOWNLOAD_CMD_RE.search(cmd):
            perm_ids.append('web_download')
            reasons.append('从网络下载或发送外部请求')
            high_impact = True
        if CLIPBOARD_EXT_RE.search(cmd):
            perm_ids.append('clipboard_apps')
            reasons.append('访问剪贴板或启动外部应用程序')
            high_impact = True
        if GIT_WRITE_RE.search(cmd):
            perm_ids.append('git_ops')
            reasons.append('执行 Git 写入/推送/重置操作')
            high_impact = True
        elif GIT_ANY_RE.search(cmd):
            perm_ids.append('git_ops')
        if RUNTIME_CMD_RE.search(cmd):
            perm_ids.append('runtime_exec')
        else:
            perm_ids.append('shell_exec')
    else:
        if 'search' in tname or 'web' in tname:
            perm_ids.append('web_search')
        elif 'browser' in tname:
            perm_ids.append('browser_ops')
        elif 'mcp' in tname:
            perm_ids.append('mcp_invoke')
        elif 'subagent' in tname or 'agent' in tname:
            perm_ids.append('subagent_invoke')
        elif 'read' in tname or 'list' in tname or 'grep' in tname or 'find' in tname:
            perm_ids.append('file_read')
        else:
            perm_ids.append('shell_exec')

    # Deduplicate preserving order
    seen = set()
    perm_ids = [x for x in perm_ids if not (x in seen or seen.add(x))]
    return {
        'permIds': perm_ids,
        'highImpact': high_impact,
        'impactText': '；'.join(reasons) if reasons else '在授权项目范围内执行常规操作',
    }


class PermissionGate:
    """Evaluates policy rules, caches per-session approvals, and blocks on user dialog when needed."""

    def __init__(self, emit_fn: Callable):
        self.emit = emit_fn
        self._lock = threading.Lock()
        self._pending: dict[str, dict] = {}
        self._session_grants: dict[str, set[str]] = {}  # chat_id -> set of (who:perm_id)

    def reset_session(self, chat_id: str) -> None:
        with self._lock:
            self._session_grants.pop(chat_id, None)

    def has_pending_for_chat(self, chat_id: str) -> bool:
        with self._lock:
            return any(req['chatId'] == chat_id and not req['event'].is_set() for req in self._pending.values())

    def cancel_all_for_chat(self, chat_id: str, who: str | None = None) -> None:
        with self._lock:
            for req in list(self._pending.values()):
                if req['chatId'] == chat_id and (who is None or req['who'] == who) and not req['event'].is_set():
                    req['decision'] = 'deny'
                    req['event'].set()

    def resolve(self, req_id: str, decision: str) -> bool:
        """Called from UI thread when user clicks Allow Once / Allow Session / Deny."""
        if decision not in ('allow_once', 'allow_session', 'deny'):
            decision = 'deny'
        with self._lock:
            req = self._pending.get(req_id)
            if not req or req['event'].is_set():
                return False
            req['decision'] = decision
            if decision == 'allow_session':
                grants = self._session_grants.setdefault(req['chatId'], set())
                for pid in req['permIds']:
                    grants.add(f"{req['who']}:{pid}")
            req['event'].set()
            return True

    def _audit(self, entry: dict) -> None:
        try:
            cfg.AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with cfg.AUDIT_LOG_PATH.open('a', encoding='utf8') as f:
                f.write(cfg.pack({'time': cfg.now_iso(), **entry}) + '\n')
        except Exception:
            pass

    def evaluate(
        self,
        chat_id: str,
        who: str,
        perm_cfg: dict,
        kind: str,
        title: str,
        command: str = '',
        paths: list[str] | None = None,
        purpose: str = '',
        tool_name: str = '',
        project_dir: str = '',
        timeout_sec: float = 600.0,
    ) -> str:
        """Returns 'allow_once' | 'allow_session' | 'deny'."""
        mode, rules = effective_profile(perm_cfg, who)
        info = classify_operation(who, kind, command=command, paths=paths, tool_name=tool_name, project_dir=project_dir)
        perm_ids = info['permIds']

        # Mode 1: chat only -> always deny write/exec/external ops
        if mode == 'chat':
            self._audit({'chatId': chat_id, 'who': who, 'mode': mode, 'kind': kind, 'permIds': perm_ids, 'decision': 'deny', 'auto': True, 'reason': '仅聊天模式'})
            return 'deny'

        # Check rules: strictest wins (deny > ask > allow)
        actions = [rules.get(pid, 'ask') for pid in perm_ids]
        if 'deny' in actions:
            self._audit({'chatId': chat_id, 'who': who, 'mode': mode, 'kind': kind, 'permIds': perm_ids, 'decision': 'deny', 'auto': True, 'reason': '策略禁止'})
            return 'deny'

        # Check if already granted for this session (except high-impact system settings / sensitive paths)
        with self._lock:
            grants = self._session_grants.get(chat_id, set())
            all_granted = all(f"{who}:{pid}" in grants for pid in perm_ids)

        need_ask = ('ask' in actions) or (info['highImpact'] and not all_granted)
        if not need_ask or (all_granted and 'system_settings' not in perm_ids):
            self._audit({'chatId': chat_id, 'who': who, 'mode': mode, 'kind': kind, 'permIds': perm_ids, 'decision': 'allow_once', 'auto': True})
            return 'allow_once'

        # Interactive user authorization dialog inside Collaboration Hub
        req_id = 'perm-' + cfg.uid(12)
        ev = threading.Event()
        payload = {
            'id': req_id,
            'chatId': chat_id,
            'who': who,
            'kind': kind,
            'title': title or tool_name or kind,
            'toolName': tool_name,
            'paths': paths or [],
            'command': command or '',
            'purpose': purpose or f'{who} 请求执行 {title or kind}',
            'impact': info['impactText'],
            'highImpact': info['highImpact'],
            'permIds': perm_ids,
            'permLabels': [next((x['label'] for x in PERMISSION_ITEMS if x['id'] == pid), pid) for pid in perm_ids],
            'createdAt': cfg.now_iso(),
        }
        record = {'chatId': chat_id, 'who': who, 'permIds': perm_ids, 'event': ev, 'decision': 'deny'}
        with self._lock:
            self._pending[req_id] = record
        self.emit('permissionRequest', request=payload)
        waited = ev.wait(timeout=timeout_sec)
        with self._lock:
            rec = self._pending.pop(req_id, record)
        decision = rec['decision'] if waited else 'deny'
        self.emit('permissionResolved', id=req_id, decision=decision)
        self._audit({
            'chatId': chat_id, 'who': who, 'mode': mode, 'kind': kind,
            'permIds': perm_ids, 'command': (command or '')[:300],
            'paths': (paths or [])[:6], 'decision': decision, 'auto': False,
        })
        return decision

    def build_policy_instruction(self, who: str, perm_cfg: dict, project_dir: str) -> str:
        """Concise runtime boundary summary passed alongside official sandbox/mode flags."""
        mode, rules = effective_profile(perm_cfg, who)
        if mode == 'chat':
            return '【权限模式：仅聊天】禁止读取/修改用户项目文件，禁止运行命令或调用外部工具，仅进行纯对话分析。'
        denied = [x['label'] for x in PERMISSION_ITEMS if rules.get(x['id']) == 'deny']
        asked = [x['label'] for x in PERMISSION_ITEMS if rules.get(x['id']) == 'ask']
        mode_name = {'project_rw': '项目读写', 'autonomous': '自主工作', 'custom': '自定义权限'}.get(mode, mode)
        parts = [f'【权限模式：{mode_name} | 授权工作目录：{project_dir}】']
        if mode == 'autonomous':
            parts.append('你可以在授权项目目录内自主读写文件、编写并运行代码（使用 PATH 中的 Python、Node）、调试测试与使用已授权工具。')
        elif mode == 'project_rw':
            parts.append('你可以在授权项目目录内读取、创建和修改文件；不要运行终端命令、安装依赖或访问目录之外。')
        if denied:
            parts.append('当前明确禁止：' + '、'.join(denied) + '。')
        if asked:
            parts.append('涉及以下操作时会自动向用户申请授权：' + '、'.join(asked[:8]) + '。')
        parts.append('请勿声称未实际核验的结果；所有产出文件请保存在授权工作目录内。')
        return ' '.join(parts)

    def codex_sandbox_and_approval(self, perm_cfg: dict, project_dir: str, readonly_turn: bool = False) -> tuple[dict, str, str]:
        """Returns (sandboxPolicy, approvalPolicy, cwd) for Codex App Server."""
        mode, rules = effective_profile(perm_cfg, cfg.COD)
        if mode == 'chat':
            return {'type': 'readOnly', 'networkAccess': False}, 'never', str(cfg.CHAT_EMPTY_DIR)
        net = not readonly_turn and all(rules.get(key) == 'allow' for key in ('web_search', 'web_download', 'install_deps'))
        need_gate_cmd = any(rules.get(k) != 'allow' for k in ('shell_exec', 'runtime_exec'))
        if readonly_turn or (rules.get('file_create') == 'deny' and rules.get('file_modify') == 'deny'):
            ro_approval = 'never' if readonly_turn else ('untrusted' if need_gate_cmd else 'on-request')
            return {'type': 'readOnly', 'networkAccess': net}, ro_approval, project_dir
        # Route commands and file edits through PermissionGate whenever any write/exec item is ask or deny
        if need_gate_cmd or any(rules.get(k) != 'allow' for k in ('file_create', 'file_modify')):
            approval = 'untrusted'
        else:
            approval = 'on-request'
        sandbox = {
            'type': 'workspaceWrite',
            'writableRoots': [project_dir, str(cfg.TMP_DIR)],
            'networkAccess': net,
        }
        return sandbox, approval, project_dir

    def agy_acp_mode_and_cwd(self, perm_cfg: dict, project_dir: str, readonly_turn: bool = False) -> tuple[str, str]:
        """Returns (acpMode, cwd) for Antigravity ACP."""
        mode, rules = effective_profile(perm_cfg, cfg.AG)
        if mode == 'chat':
            return 'plan', str(cfg.CHAT_EMPTY_DIR)
        if readonly_turn or (rules.get('file_create') == 'deny' and rules.get('file_modify') == 'deny'):
            return 'plan', project_dir
        if mode == 'project_rw':
            # Use 'default' so shell commands & deletes are intercepted by session/request_permission,
            # while our PermissionGate auto-approves in-project file_create/file_modify!
            return 'default', project_dir
        if mode == 'autonomous':
            # If any normally-auto operation is explicitly set to ask/deny, use 'default' so gate checks every tool;
            # otherwise 'auto' runs safe workspace edits & commands smoothly and asks on high-impact actions.
            return 'auto', project_dir
        # Custom mode: use 'default' so every write/command flows through PermissionGate!
        return 'default', project_dir
