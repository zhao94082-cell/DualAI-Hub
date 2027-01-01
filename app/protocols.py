# -*- coding: utf-8 -*-
"""Official persistent bidirectional protocol adapters for Codex App Server & Antigravity ACP,
with transparent legacy CLI fallback."""
from __future__ import annotations
import base64, concurrent.futures, ctypes as ct, json, mimetypes, os, re, subprocess as sp, threading, time
from pathlib import Path
from typing import Any, Callable
import config_store as cfg
import permissions as perm

# Windows Job Object helper for clean child process termination on exit/cancel
_K = ct.WinDLL('kernel32', use_last_error=True)
_H = ct.c_void_p
for _fn, _args, _rv in [
    ('CreateJobObjectW', [_H, _H], _H),
    ('SetInformationJobObject', [_H, ct.c_int, _H, ct.c_uint], ct.c_int),
    ('AssignProcessToJobObject', [_H, _H], ct.c_int),
    ('TerminateJobObject', [_H, ct.c_uint], ct.c_int),
    ('CloseHandle', [_H], ct.c_int),
]:
    _f = getattr(_K, _fn)
    _f.argtypes = _args
    _f.restype = _rv


def _make_job():
    job = _K.CreateJobObjectW(None, None)
    if not job:
        return None
    buf = ct.create_string_buffer(144 if ct.sizeof(_H) == 8 else 112)
    ct.c_uint.from_buffer(buf, 16).value = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not _K.SetInformationJobObject(job, 9, buf, len(buf)):
        _K.CloseHandle(job)
        return None
    return job


def _status_label_for_tool(name: str, kind: str = '', command: str = '') -> str:
    n = (name or '').lower()
    k = (kind or '').lower()
    c = (command or '').lower()
    if any(w in c for w in ('pytest', 'unittest', 'npm test', 'test_', 'vitest')) or 'test' in n:
        return '正在进行测试'
    if k in ('read',) or any(w in n for w in ('read_file', 'view_file', 'list_dir', 'find_by_name', 'grep', 'glob')):
        return '正在阅读文件'
    if k in ('edit', 'file_change') or any(w in n for w in ('write_file', 'edit_file', 'replace_file', 'apply_patch', 'filechange')):
        return '正在修改文件'
    if k in ('search', 'web_search') or any(w in n for w in ('search_web', 'web_search', 'read_url', 'fetch')):
        return '正在搜索资料'
    if k in ('execute', 'command') or any(w in n for w in ('run_command', 'command', 'shell', 'exec', 'terminal')):
        if any(w in c for w in ('python', 'node', 'rscript', '.py', '.js')):
            return '正在运行代码'
        return '正在执行命令'
    if 'mcp' in n or k == 'mcp':
        return '正在调用 MCP 工具'
    return '正在调用工具'


class JsonRpcStdioProcess:
    """Thread-safe bidirectional JSON-RPC 2.0 over stdio."""

    def __init__(self, name: str, args: list[str], cwd: str, env: dict,
                 on_notification: Callable[[str, dict], None],
                 on_request: Callable[[Any, str, dict], dict],
                 on_exit: Callable[[int | None], None] | None = None):
        self.name = name
        self.args = args
        self.cwd = cwd
        self.env = env
        self.on_notification = on_notification
        self.on_request = on_request
        self.on_exit = on_exit
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._next_id = 1
        self._pending: dict[int, concurrent.futures.Future] = {}
        self.proc: sp.Popen | None = None
        self.job = None
        self.alive = False
        self._stderr_tail: list[str] = []

    def start(self) -> None:
        self.job = _make_job()
        self.proc = sp.Popen(
            self.args,
            cwd=self.cwd,
            env=self.env,
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=sp.PIPE,
            creationflags=sp.CREATE_NO_WINDOW,
        )
        if self.job:
            _K.AssignProcessToJobObject(self.job, int(self.proc._handle))
        self.alive = True
        threading.Thread(target=self._read_stdout, daemon=True, name=f'{self.name}-stdout').start()
        threading.Thread(target=self._read_stderr, daemon=True, name=f'{self.name}-stderr').start()

    def _read_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        try:
            for raw in self.proc.stderr:
                line = raw.decode('utf8', 'replace').strip()
                if line:
                    self._stderr_tail.append(line)
                    if len(self._stderr_tail) > 30:
                        self._stderr_tail.pop(0)
        except Exception:
            pass

    def _read_stdout(self) -> None:
        assert self.proc and self.proc.stdout
        try:
            for raw in self.proc.stdout:
                line = raw.decode('utf8', 'replace').strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                if not isinstance(msg, dict):
                    continue
                has_id = 'id' in msg and msg['id'] is not None
                has_method = 'method' in msg
                if has_id and not has_method:
                    fut = None
                    with self._lock:
                        fut = self._pending.pop(msg['id'], None)
                    if fut and not fut.done():
                        if 'error' in msg and msg['error'] is not None:
                            fut.set_exception(RuntimeError(json.dumps(msg['error'], ensure_ascii=False)))
                        else:
                            fut.set_result(msg.get('result'))
                elif has_id and has_method:
                    # Dispatch server->client requests on a worker thread so reader never deadlocks!
                    req_id = msg['id']
                    method = msg['method']
                    params = msg.get('params') or {}
                    threading.Thread(
                        target=self._handle_server_request,
                        args=(req_id, method, params),
                        daemon=True,
                        name=f'{self.name}-req-{req_id}',
                    ).start()
                elif has_method:
                    try:
                        self.on_notification(msg['method'], msg.get('params') or {})
                    except Exception:
                        pass
        finally:
            self.alive = False
            rc = self.proc.poll() if self.proc else None
            err = RuntimeError(f'{self.name} 协议进程已退出 (code={rc}): ' + ' | '.join(self._stderr_tail[-3:]))
            with self._lock:
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(err)
                self._pending.clear()
            if self.on_exit:
                try:
                    self.on_exit(rc)
                except Exception:
                    pass

    def _handle_server_request(self, req_id: Any, method: str, params: dict) -> None:
        try:
            resp = self.on_request(req_id, method, params)
            if not isinstance(resp, dict):
                resp = {'result': resp}
            if 'error' in resp:
                self._send({'jsonrpc': '2.0', 'id': req_id, 'error': resp['error']})
            else:
                self._send({'jsonrpc': '2.0', 'id': req_id, 'result': resp.get('result', resp)})
        except Exception as ex:
            self._send({'jsonrpc': '2.0', 'id': req_id, 'error': {'code': -32000, 'message': str(ex)[:300]}})

    def _send(self, payload: dict) -> None:
        if not self.proc or not self.proc.stdin or not self.alive:
            raise RuntimeError(f'{self.name} 连接未就绪')
        data = (json.dumps(payload, ensure_ascii=False) + '\n').encode('utf8')
        with self._write_lock:
            self.proc.stdin.write(data)
            self.proc.stdin.flush()

    def notify(self, method: str, params: dict | None = None) -> None:
        self._send({'jsonrpc': '2.0', 'method': method, 'params': params or {}})

    def call(self, method: str, params: dict | None = None, timeout: float | None = 60.0) -> Any:
        fut: concurrent.futures.Future = concurrent.futures.Future()
        with self._lock:
            if not self.alive:
                raise RuntimeError(f'{self.name} 连接已关闭')
            rid = self._next_id
            self._next_id += 1
            self._pending[rid] = fut
        try:
            self._send({'jsonrpc': '2.0', 'id': rid, 'method': method, 'params': params or {}})
        except Exception:
            with self._lock:
                self._pending.pop(rid, None)
            raise
        return fut.result(timeout=timeout)

    def close(self) -> None:
        self.alive = False
        if self.proc:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        if self.job:
            try:
                _K.TerminateJobObject(self.job, 0)
                _K.CloseHandle(self.job)
            except Exception:
                pass
            self.job = None


class CodexAppServerClient:
    """Persistent Codex App Server client supporting threads, streaming, approvals, steer & interrupt."""

    def __init__(self, gate: perm.PermissionGate):
        self.gate = gate
        self._lock = threading.RLock()
        self.rpc: JsonRpcStdioProcess | None = None
        self.initialized = False
        self.init_info: dict = {}
        self.loaded_threads: set[str] = set()
        # threadId -> active turn context
        self._turns: dict[str, dict] = {}
        self._turn_lock = threading.Lock()
        self.exe = cfg.detect_codex_exe()

    def ensure_connected(self) -> None:
        with self._lock:
            if self.rpc and self.rpc.alive and self.initialized:
                return
            self.exe = cfg.detect_codex_exe()
            if not self.exe or not self.exe.is_file():
                raise RuntimeError('未找到本机 Codex CLI (codex.exe)')
            if self.rpc:
                self.rpc.close()
            self.loaded_threads.clear()
            log_dir = cfg.root_dir('work', 'desktop', 'v2', 'cli')
            self.rpc = JsonRpcStdioProcess(
                name='codex-app-server',
                args=[str(self.exe), 'app-server', '--listen', 'stdio://', '--log-dir', str(log_dir)],
                cwd=str(cfg.ROOT),
                env=cfg.codex_env(),
                on_notification=self._on_notification,
                on_request=self._on_request,
                on_exit=self._on_exit,
            )
            self.rpc.start()
            self.init_info = self.rpc.call('initialize', {
                'clientInfo': {'name': 'duo_collab_hub', 'title': '双 AI 协作中心 2.0', 'version': '2.0.0'},
                'capabilities': {'experimentalApi': True},
            }, timeout=30)
            self.rpc.notify('initialized', {})
            self.initialized = True

    def _on_exit(self, rc: int | None) -> None:
        self.initialized = False
        self.loaded_threads.clear()
        with self._turn_lock:
            for ctx in self._turns.values():
                if not ctx['done'].is_set():
                    ctx['error'] = f'Codex App Server 意外退出 (code={rc})'
                    ctx['done'].set()

    def _on_notification(self, method: str, params: dict) -> None:
        tid = params.get('threadId') or params.get('thread', {}).get('id') or ''
        with self._turn_lock:
            ctx = self._turns.get(tid)
        if not ctx:
            return
        emit = ctx['on_event']

        if method == 'turn/started':
            turn = params.get('turn') or {}
            ctx['turnId'] = turn.get('id') or ctx.get('turnId', '')
            emit({'type': 'status', 'status': '正在思考', 'turnId': ctx['turnId']})
        elif method == 'item/agentMessage/delta':
            delta = params.get('delta') or ''
            if delta:
                ctx['text'] += delta
                emit({'type': 'delta', 'text': ctx['text']})
        elif method == 'item/started':
            item = params.get('item') or {}
            itype = item.get('type', '')
            iid = item.get('id') or cfg.uid(8)
            if itype == 'commandExecution':
                cmd = item.get('command') or ''
                label = _status_label_for_tool('commandExecution', 'command', cmd)
                ev = {'id': iid, 'name': 'commandExecution', 'kind': 'command', 'title': cmd[:120] or '执行终端命令', 'command': cmd, 'status': 'running', 'output': ''}
                ctx['tools'][iid] = ev
                emit({'type': 'tool', 'tool': ev, 'status': label})
            elif itype == 'fileChange':
                changes = item.get('changes') or []
                paths = [c.get('path', '') for c in changes if isinstance(c, dict)]
                ev = {'id': iid, 'name': 'fileChange', 'kind': 'edit', 'title': '修改文件 ' + ', '.join(Path(p).name for p in paths[:3]), 'paths': paths, 'status': 'running', 'output': ''}
                ctx['tools'][iid] = ev
                emit({'type': 'tool', 'tool': ev, 'status': '正在修改文件'})
            elif itype == 'mcpToolCall':
                srv = item.get('server') or ''
                tn = item.get('tool') or ''
                ev = {'id': iid, 'name': f'mcp:{srv}/{tn}', 'kind': 'mcp', 'title': f'MCP · {srv}/{tn}', 'status': 'running', 'output': ''}
                ctx['tools'][iid] = ev
                emit({'type': 'tool', 'tool': ev, 'status': '正在调用 MCP 工具'})
            elif itype == 'webSearch':
                q = item.get('query') or ''
                ev = {'id': iid, 'name': 'webSearch', 'kind': 'search', 'title': f'联网搜索：{q[:90]}', 'status': 'running', 'output': ''}
                ctx['tools'][iid] = ev
                emit({'type': 'tool', 'tool': ev, 'status': '正在搜索资料'})
            elif itype == 'collabToolCall':
                ev = {'id': iid, 'name': 'subagent', 'kind': 'tool', 'title': '调用子智能体协作', 'status': 'running', 'output': ''}
                ctx['tools'][iid] = ev
                emit({'type': 'tool', 'tool': ev, 'status': '正在调用工具'})
        elif method == 'item/commandExecution/outputDelta':
            iid = params.get('itemId') or ''
            delta = params.get('delta') or ''
            if iid in ctx['tools'] and delta:
                t = ctx['tools'][iid]
                t['output'] = (t.get('output', '') + delta)[-4000:]
                emit({'type': 'tool', 'tool': t})
        elif method == 'item/fileChange/outputDelta':
            iid = params.get('itemId') or ''
            delta = params.get('delta') or ''
            if iid in ctx['tools'] and delta:
                t = ctx['tools'][iid]
                t['output'] = (t.get('output', '') + delta)[-4000:]
                emit({'type': 'tool', 'tool': t})
        elif method == 'item/mcpToolCall/progress':
            iid = params.get('itemId') or ''
            msg = params.get('message') or ''
            if iid in ctx['tools'] and msg:
                t = ctx['tools'][iid]
                t['output'] = (t.get('output', '') + '\n' + msg)[-4000:]
                emit({'type': 'tool', 'tool': t})
        elif method == 'item/completed':
            item = params.get('item') or {}
            itype = item.get('type', '')
            iid = item.get('id') or ''
            if itype == 'agentMessage':
                txt = item.get('text') or ''
                if txt and len(txt) >= len(ctx['text']):
                    ctx['text'] = txt
                    emit({'type': 'delta', 'text': ctx['text']})
            elif iid in ctx['tools']:
                t = ctx['tools'][iid]
                st = item.get('status') or 'completed'
                t['status'] = 'failed' if st in ('failed', 'declined', 'cancelled') else 'completed'
                if itype == 'commandExecution':
                    out = item.get('aggregatedOutput') or t.get('output', '')
                    t['output'] = str(out)[-4000:]
                    t['exitCode'] = item.get('exitCode')
                elif itype == 'fileChange':
                    changes = item.get('changes') or []
                    t['paths'] = [c.get('path', '') for c in changes if isinstance(c, dict)]
                elif itype == 'mcpToolCall':
                    res = item.get('result') or item.get('error') or ''
                    if res:
                        t['output'] = json.dumps(res, ensure_ascii=False)[:2500]
                emit({'type': 'tool', 'tool': t})
        elif method == 'turn/plan/updated':
            plan = params.get('plan') or []
            emit({'type': 'plan', 'plan': [{'step': p.get('step', ''), 'status': p.get('status', 'pending')} for p in plan if isinstance(p, dict)]})
        elif method == 'thread/tokenUsage/updated':
            emit({'type': 'usage', 'usage': params.get('tokenUsage') or {}})
        elif method == 'turn/completed':
            turn = params.get('turn') or {}
            status = turn.get('status', 'completed')
            if status == 'failed':
                err = turn.get('error') or {}
                ctx['error'] = err.get('message') or json.dumps(err, ensure_ascii=False)
            elif status == 'interrupted':
                ctx['interrupted'] = True
            ctx['done'].set()
        elif method == 'error':
            err = params.get('error') or {}
            if not params.get('willRetry'):
                ctx['error'] = err.get('message') or json.dumps(err, ensure_ascii=False)
                ctx['done'].set()

    def _on_request(self, req_id: Any, method: str, params: dict) -> dict:
        tid = params.get('threadId') or params.get('conversationId') or ''
        with self._turn_lock:
            ctx = self._turns.get(tid)
        if not ctx:
            # Deny orphaned requests safely
            if method == 'item/permissions/requestApproval':
                return {'result': {'permissions': {}, 'scope': 'turn'}}
            if method in ('applyPatchApproval', 'execCommandApproval'):
                return {'result': {'decision': 'denied'}}
            return {'result': {'decision': 'decline'}}

        emit = ctx['on_event']
        emit({'type': 'status', 'status': '正在等待用户授权'})

        if method == 'item/commandExecution/requestApproval':
            cmd = params.get('command') or ''
            cwd = params.get('cwd') or ctx['cwd']
            reason = params.get('reason') or 'Codex 请求执行终端命令'
            net_ctx = params.get('networkApprovalContext')
            if net_ctx:
                reason += f"（访问网络：{net_ctx.get('host', '')}）"
            dec = self.gate.evaluate(
                chat_id=ctx['chatId'], who=cfg.COD, perm_cfg=ctx['permCfg'],
                kind='command', title='执行命令', command=cmd, paths=[cwd] if cwd else [],
                purpose=reason, tool_name='commandExecution', project_dir=ctx['projectDir'],
            )
            emit({'type': 'status', 'status': '正在执行命令' if dec != 'deny' else '权限已拒绝'})
            mapped = 'decline' if dec == 'deny' else 'accept'
            return {'result': {'decision': mapped}}

        if method == 'item/fileChange/requestApproval':
            grant_root = params.get('grantRoot') or ''
            reason = params.get('reason') or 'Codex 请求修改文件'
            dec = self.gate.evaluate(
                chat_id=ctx['chatId'], who=cfg.COD, perm_cfg=ctx['permCfg'],
                kind='file_change', title='修改文件', paths=[grant_root] if grant_root else [],
                purpose=reason, tool_name='fileChange', project_dir=ctx['projectDir'],
            )
            emit({'type': 'status', 'status': '正在修改文件' if dec != 'deny' else '权限已拒绝'})
            mapped = 'decline' if dec == 'deny' else 'accept'
            return {'result': {'decision': mapped}}

        if method == 'item/permissions/requestApproval':
            req_perms = params.get('permissions') or {}
            fs_p = req_perms.get('fileSystem') or {}
            paths = list(fs_p.get('write') or []) + list(fs_p.get('read') or [])
            reason = params.get('reason') or 'Codex 请求扩展目录或网络沙箱权限'
            dec = self.gate.evaluate(
                chat_id=ctx['chatId'], who=cfg.COD, perm_cfg=ctx['permCfg'],
                kind='permissions', title='请求额外权限', paths=paths,
                purpose=reason, tool_name='requestPermissions', project_dir=ctx['projectDir'],
            )
            if dec == 'deny':
                return {'result': {'permissions': {}, 'scope': 'turn'}}
            scope = 'turn'
            return {'result': {'permissions': req_perms, 'scope': scope}}

        if method in ('applyPatchApproval', 'execCommandApproval'):
            cmd = ' '.join(params.get('command') or []) if isinstance(params.get('command'), list) else str(params.get('command') or '')
            paths = list((params.get('fileChanges') or {}).keys()) if isinstance(params.get('fileChanges'), dict) else []
            dec = self.gate.evaluate(
                chat_id=ctx['chatId'], who=cfg.COD, perm_cfg=ctx['permCfg'],
                kind='file_change' if method == 'applyPatchApproval' else 'command',
                title='应用补丁' if method == 'applyPatchApproval' else '执行命令',
                command=cmd, paths=paths, purpose=params.get('reason') or method,
                tool_name=method, project_dir=ctx['projectDir'],
            )
            mapped = 'denied' if dec == 'deny' else 'approved'
            return {'result': {'decision': mapped}}

        if method == 'mcpServer/elicitation/request':
            srv = params.get('serverName') or 'MCP'
            dec = self.gate.evaluate(
                chat_id=ctx['chatId'], who=cfg.COD, perm_cfg=ctx['permCfg'],
                kind='mcp', title=f'MCP 请求 ({srv})',
                purpose=params.get('message') or f'MCP 服务 {srv} 请求授权',
                tool_name=srv, project_dir=ctx['projectDir'],
            )
            return {'result': {'action': 'accept' if dec != 'deny' else 'decline'}}

        if method == 'item/tool/requestUserInput':
            # A permission grant is not an answer to an arbitrary user question.
            return {'result': {'answers': {}}}

        return {'error': {'code': -32601, 'message': f'unsupported request: {method}'}}

    def list_capabilities(self, cwd: str) -> dict:
        self.ensure_connected()
        assert self.rpc
        out: dict[str, Any] = {'connected': True, 'exe': str(self.exe), 'models': [], 'skills': [], 'mcpServers': [], 'plugins': [], 'apps': [], 'sandbox': {}}
        try:
            ml = self.rpc.call('model/list', {}, timeout=20)
            out['models'] = ml.get('data', []) if isinstance(ml, dict) else []
        except Exception as ex:
            out['modelsError'] = str(ex)
        try:
            sk = self.rpc.call('skills/list', {'cwds': [cwd]}, timeout=20)
            items = []
            for entry in (sk.get('data') or [] if isinstance(sk, dict) else []):
                items.extend(entry.get('skills') or [])
            out['skills'] = items
        except Exception as ex:
            out['skillsError'] = str(ex)
        try:
            mc = self.rpc.call('mcpServerStatus/list', {}, timeout=20)
            out['mcpServers'] = mc.get('data', []) if isinstance(mc, dict) else []
        except Exception as ex:
            out['mcpError'] = str(ex)
        try:
            pl = self.rpc.call('plugin/installed', {}, timeout=20)
            plugins = []
            for mp in (pl.get('marketplaces') or [] if isinstance(pl, dict) else []):
                plugins.extend(mp.get('plugins') or [])
            out['plugins'] = plugins
        except Exception:
            pass
        try:
            ap = self.rpc.call('app/installed', {}, timeout=20)
            out['apps'] = ap.get('apps', []) if isinstance(ap, dict) else []
        except Exception:
            pass
        try:
            out['sandbox'] = self.rpc.call('windowsSandbox/readiness', {}, timeout=15) or {}
        except Exception:
            pass
        return out

    def ensure_thread(self, thread_id: str | None, cwd: str, model: str, perm_cfg: dict, readonly_turn: bool = False) -> str:
        self.ensure_connected()
        assert self.rpc
        sandbox_policy, approval_policy, eff_cwd = self.gate.codex_sandbox_and_approval(perm_cfg, cwd, readonly_turn)
        sandbox_mode = 'read-only' if sandbox_policy['type'] == 'readOnly' else 'workspace-write'
        if thread_id:
            if thread_id in self.loaded_threads:
                return thread_id
            try:
                res = self.rpc.call('thread/resume', {
                    'threadId': thread_id,
                    'cwd': eff_cwd,
                    'approvalPolicy': approval_policy,
                    'approvalsReviewer': 'user',
                    'sandbox': sandbox_mode,
                    **({'model': model} if model else {}),
                }, timeout=30)
                tid = res.get('thread', {}).get('id') or thread_id
                self.loaded_threads.add(tid)
                return tid
            except Exception:
                pass
        res = self.rpc.call('thread/start', {
            'cwd': eff_cwd,
            'approvalPolicy': approval_policy,
            'approvalsReviewer': 'user',
            'sandbox': sandbox_mode,
            'ephemeral': False,
            **({'model': model} if model else {}),
        }, timeout=30)
        tid = res['thread']['id']
        self.loaded_threads.add(tid)
        return tid

    def run_turn(
        self,
        chat_id: str,
        thread_id: str | None,
        prompt: str,
        images: list[Path],
        project_dir: str,
        model: str,
        effort: str,
        perm_cfg: dict,
        readonly_turn: bool,
        timeout_sec: int,
        on_event: Callable[[dict], None],
        cancel_ev: threading.Event,
    ) -> dict:
        self.ensure_connected()
        assert self.rpc
        sandbox_policy, approval_policy, eff_cwd = self.gate.codex_sandbox_and_approval(perm_cfg, project_dir, readonly_turn)
        tid = self.ensure_thread(thread_id, project_dir, model, perm_cfg, readonly_turn)

        done_ev = threading.Event()
        ctx = {
            'chatId': chat_id,
            'threadId': tid,
            'turnId': '',
            'cwd': eff_cwd,
            'projectDir': project_dir,
            'permCfg': perm.default_permission_config() if readonly_turn else perm_cfg,
            'on_event': on_event,
            'text': '',
            'tools': {},
            'error': '',
            'interrupted': False,
            'done': done_ev,
        }
        with self._turn_lock:
            self._turns[tid] = ctx

        user_inputs: list[dict] = [{'type': 'text', 'text': prompt}]
        for im in images:
            if Path(im).is_file():
                user_inputs.append({'type': 'localImage', 'path': str(im)})

        params: dict[str, Any] = {
            'threadId': tid,
            'input': user_inputs,
            'cwd': eff_cwd,
            'approvalPolicy': approval_policy,
            'approvalsReviewer': 'user',
            'sandboxPolicy': sandbox_policy,
        }
        if model:
            params['model'] = model
        if effort and effort != 'default':
            params['effort'] = effort

        try:
            start_res = self.rpc.call('turn/start', params, timeout=45)
            ctx['turnId'] = (start_res.get('turn') or {}).get('id') or ''
            on_event({'type': 'started', 'threadId': tid, 'turnId': ctx['turnId'], 'status': '正在思考'})

            deadline = (time.monotonic() + timeout_sec) if timeout_sec and timeout_sec > 0 else None
            while not done_ev.is_set():
                if cancel_ev.is_set():
                    self.interrupt(tid, ctx['turnId'])
                    done_ev.wait(timeout=8)
                    raise RuntimeError('本轮已打断')
                if deadline and time.monotonic() > deadline:
                    self.interrupt(tid, ctx['turnId'])
                    done_ev.wait(timeout=5)
                    raise RuntimeError(f'Codex 任务超过设定时限（{timeout_sec} 秒），已中止')
                done_ev.wait(timeout=0.25)

            if ctx['interrupted'] or cancel_ev.is_set():
                raise RuntimeError('本轮已打断')
            if ctx['error']:
                raise RuntimeError(f"Codex 执行失败：{ctx['error']}")
            return {
                'threadId': tid,
                'turnId': ctx['turnId'],
                'text': ctx['text'].strip(),
                'tools': list(ctx['tools'].values()),
                'protocol': 'codex-app-server',
            }
        finally:
            with self._turn_lock:
                self._turns.pop(tid, None)

    def steer(self, thread_id: str, text: str) -> bool:
        with self._turn_lock:
            ctx = self._turns.get(thread_id)
        if not ctx or not ctx.get('turnId') or not self.rpc or not self.rpc.alive:
            return False
        try:
            self.rpc.call('turn/steer', {
                'threadId': thread_id,
                'expectedTurnId': ctx['turnId'],
                'input': [{'type': 'text', 'text': text}],
            }, timeout=15)
            return True
        except Exception:
            return False

    def interrupt(self, thread_id: str, turn_id: str = '') -> None:
        if not self.rpc or not self.rpc.alive:
            return
        try:
            if not turn_id:
                with self._turn_lock:
                    turn_id = (self._turns.get(thread_id) or {}).get('turnId', '')
            if turn_id:
                self.rpc.call('turn/interrupt', {'threadId': thread_id, 'turnId': turn_id}, timeout=10)
        except Exception:
            pass

    def compact(self, thread_id: str) -> bool:
        self.ensure_connected()
        assert self.rpc
        if not thread_id:
            return False
        self.rpc.call('thread/compact/start', {'threadId': thread_id}, timeout=30)
        return True

    def close(self) -> None:
        with self._lock:
            if self.rpc:
                self.rpc.close()
                self.rpc = None
            self.initialized = False
            self.loaded_threads.clear()


class ModeError(RuntimeError):
    """The requested permission boundary could not be confirmed."""


class AgyAcpClient:
    """Persistent Antigravity ACP client supporting native sessions, image input, tool streaming,
    thought levels, and interactive permission callbacks."""

    def __init__(self, gate: perm.PermissionGate):
        self.gate = gate
        self._lock = threading.RLock()
        self.rpc: JsonRpcStdioProcess | None = None
        self.initialized = False
        self.init_info: dict = {}
        self.exe = cfg.detect_agy_exe()
        self.loaded_sessions: dict[str, dict] = {}  # sessionId -> {'cwd', 'configOptions', 'models', 'modes'}
        self._turns: dict[str, dict] = {}  # sessionId -> active turn ctx
        self._turn_lock = threading.Lock()
        self.last_catalog: dict = {}

    def ensure_connected(self) -> None:
        with self._lock:
            if self.rpc and self.rpc.alive and self.initialized:
                return
            self.exe = cfg.detect_agy_exe()
            if not self.exe or not self.exe.is_file():
                raise RuntimeError('未找到本机 Antigravity CLI (agy.exe)')
            if self.rpc:
                self.rpc.close()
            self.loaded_sessions.clear()
            log_file = cfg.V2_LOGS / 'agy-acp.log'
            self.rpc = JsonRpcStdioProcess(
                name='agy-acp',
                args=[str(self.exe), 'acp', '--stdio', '--log-file', str(log_file)],
                cwd=str(cfg.ROOT),
                env=cfg.agy_env(),
                on_notification=self._on_notification,
                on_request=self._on_request,
                on_exit=self._on_exit,
            )
            self.rpc.start()
            self.init_info = self.rpc.call('initialize', {
                'protocolVersion': 1,
                'clientCapabilities': {
                    'fs': {'readTextFile': False, 'writeTextFile': False},
                    'terminal': False,
                },
                'clientInfo': {'name': 'duo_collab_hub', 'version': '2.0.0'},
            }, timeout=30)
            self.initialized = True

    def _on_exit(self, rc: int | None) -> None:
        self.initialized = False
        self.loaded_sessions.clear()
        with self._turn_lock:
            for ctx in self._turns.values():
                ctx['error'] = f'Antigravity ACP 意外退出 (code={rc})'

    def _on_notification(self, method: str, params: dict) -> None:
        if method != 'session/update':
            return
        sid = params.get('sessionId') or ''
        upd = params.get('update') or {}
        kind = upd.get('sessionUpdate', '')
        with self._turn_lock:
            ctx = self._turns.get(sid)
        if not ctx:
            return
        emit = ctx['on_event']

        if kind == 'agent_message_chunk':
            content = upd.get('content') or {}
            txt = content.get('text') or ''
            if txt:
                ctx['text'] += txt
                emit({'type': 'delta', 'text': ctx['text']})
        elif kind in ('tool_call', 'tool_call_update'):
            tid = upd.get('toolCallId') or cfg.uid(8)
            name = upd.get('name') or ''
            args = upd.get('args') or {}
            tkind = upd.get('kind') or ''
            title = upd.get('title') or name or '调用工具'
            status = upd.get('status') or 'in_progress'
            locs = [loc.get('path', '') for loc in (upd.get('locations') or []) if isinstance(loc, dict)]
            cmd = args.get('CommandLine') or args.get('command') or ''
            prev = ctx['tools'].get(tid, {'id': tid, 'name': name, 'kind': tkind, 'title': title, 'paths': locs, 'command': cmd, 'status': 'running', 'output': ''})
            if name:
                prev['name'] = name
            if title:
                prev['title'] = title
            if tkind:
                prev['kind'] = tkind
            if locs:
                prev['paths'] = locs
            if cmd:
                prev['command'] = cmd
            if status in ('completed', 'done', 'succeeded'):
                prev['status'] = 'completed'
            elif status in ('failed', 'error', 'cancelled', 'rejected'):
                prev['status'] = 'failed'
            elif status == 'pending':
                prev['status'] = 'waiting'
            else:
                prev['status'] = 'running'
            raw_out = upd.get('rawOutput') or upd.get('content')
            if raw_out:
                if isinstance(raw_out, str):
                    prev['output'] = raw_out[-4000:]
                else:
                    prev['output'] = json.dumps(raw_out, ensure_ascii=False)[:3000]
            ctx['tools'][tid] = prev
            label = _status_label_for_tool(prev['name'], prev['kind'], prev.get('command', ''))
            emit({'type': 'tool', 'tool': prev, 'status': label})
        elif kind == 'plan':
            entries = upd.get('entries') or upd.get('plan') or []
            emit({'type': 'plan', 'plan': [
                {'step': e.get('content') or e.get('step') or '', 'status': e.get('status', 'pending')}
                for e in entries if isinstance(e, dict)
            ]})
        elif kind == 'usage_update':
            emit({'type': 'usage', 'usage': upd})

    def _on_request(self, req_id: Any, method: str, params: dict) -> dict:
        if method != 'session/request_permission':
            return {'error': {'code': -32601, 'message': f'unsupported ACP request: {method}'}}
        sid = params.get('sessionId') or ''
        tc = params.get('toolCall') or {}
        options = params.get('options') or []

        def pick_option(want: str) -> dict:
            # want in ('allow_once', 'allow_session', 'deny')
            if want == 'deny':
                for o in options:
                    if o.get('kind') in ('reject_once', 'reject_always') or 'reject' in str(o.get('optionId', '')).lower() or 'deny' in str(o.get('optionId', '')).lower():
                        return {'result': {'outcome': {'outcome': 'selected', 'optionId': o['optionId']}}}
                return {'result': {'outcome': {'outcome': 'cancelled'}}}
            # Session grants stay in the Hub. Never choose permanent ACP permissions.
            for o in options:
                if o.get('kind') == 'allow_once' and o.get('optionId'):
                    return {'result': {'outcome': {'outcome': 'selected', 'optionId': o['optionId']}}}
            # Do NOT silently escalate allow_once to allow_always; cancel safely if only permanent option exists
            return {'result': {'outcome': {'outcome': 'cancelled'}}}

        with self._turn_lock:
            ctx = self._turns.get(sid)
        if not ctx:
            return pick_option('deny')

        emit = ctx['on_event']
        emit({'type': 'status', 'status': '正在等待用户授权'})

        tname = tc.get('name') or ''
        tkind = tc.get('kind') or ''
        title = tc.get('title') or tname or '操作授权'
        args = tc.get('args') or {}
        cmd = args.get('CommandLine') or args.get('command') or ''
        paths = [loc.get('path', '') for loc in (tc.get('locations') or []) if isinstance(loc, dict)]
        for k in ('Path', 'path', 'TargetFile', 'DirectoryPath', 'SearchPath'):
            if args.get(k) and args[k] not in paths:
                paths.append(str(args[k]))

        dec = self.gate.evaluate(
            chat_id=ctx['chatId'], who=cfg.AG, perm_cfg=ctx['permCfg'],
            kind=tkind or tname, title=title, command=cmd, paths=paths,
            purpose=f'Antigravity 请求执行 {title}',
            tool_name=tname, project_dir=ctx['projectDir'],
        )
        emit({'type': 'status', 'status': _status_label_for_tool(tname, tkind, cmd) if dec != 'deny' else '权限已拒绝'})
        return pick_option(dec)

    def _split_model_and_thought(self, model_id: str, explicit_thought: str) -> tuple[str, str]:
        m = re.match(r'^(.+?)-(low|medium|high|xhigh)$', model_id or '')
        if m:
            base, suffix = m.group(1), m.group(2)
            return base, (explicit_thought if explicit_thought and explicit_thought != 'default' else suffix)
        return model_id, (explicit_thought if explicit_thought and explicit_thought != 'default' else '')

    def _session_has_model(self, meta: dict) -> bool:
        if not isinstance(meta, dict):
            return False
        opts = meta.get('configOptions') or []
        has_opt = any(isinstance(o, dict) and o.get('id') == 'model' and (o.get('options') or o.get('currentValue')) for o in opts)
        avail = (meta.get('models') or {}).get('availableModels') or []
        cur = (meta.get('models') or {}).get('currentModelId') or ''
        return has_opt or bool(avail) or bool(cur)

    def ensure_session(self, session_id: str | None, cwd: str, force_new: bool = False) -> tuple[str, dict]:
        self.ensure_connected()
        assert self.rpc
        if not force_new and session_id and session_id in self.loaded_sessions:
            meta = self.loaded_sessions[session_id]
            if Path(meta.get('cwd', '')).resolve() == Path(cwd).resolve() and self._session_has_model(meta):
                return session_id, meta
            # Drop stale/broken session without model config
            self.loaded_sessions.pop(session_id, None)
        if not force_new and session_id:
            for method in ('session/resume', 'session/load'):
                try:
                    res = self.rpc.call(method, {'sessionId': session_id, 'cwd': cwd, 'mcpServers': []}, timeout=35)
                    if isinstance(res, dict):
                        meta = {
                            'cwd': cwd,
                            'models': res.get('models') or {},
                            'modes': res.get('modes') or {},
                            'configOptions': res.get('configOptions') or [],
                        }
                        if self._session_has_model(meta):
                            self.loaded_sessions[session_id] = meta
                            self._update_catalog(meta)
                            return session_id, meta
                except Exception:
                    continue
        # Create new session, retrying briefly if initial loadCodeAssist/fetchAvailableModels hit transient EOF
        for attempt in range(3):
            res = self.rpc.call('session/new', {'cwd': cwd, 'mcpServers': []}, timeout=45)
            sid = res['sessionId']
            meta = {
                'cwd': cwd,
                'models': res.get('models') or {},
                'modes': res.get('modes') or {},
                'configOptions': res.get('configOptions') or [],
            }
            if self._session_has_model(meta):
                self.loaded_sessions[sid] = meta
                self._update_catalog(meta)
                return sid, meta
            # Broken session (no model config due to transient network EOF): close and retry
            try:
                self.rpc.call('session/close', {'sessionId': sid}, timeout=8)
            except Exception:
                pass
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError('未获取到 Antigravity 模型，请先完成独立目录授权并检查网络。')

    def _update_catalog(self, meta: dict) -> None:
        if meta.get('models') or meta.get('configOptions'):
            self.last_catalog = {
                'models': meta.get('models') or {},
                'modes': meta.get('modes') or {},
                'configOptions': meta.get('configOptions') or [],
            }

    def list_capabilities(self, cwd: str) -> dict:
        self.ensure_connected()
        sid, meta = self.ensure_session(None, cwd)
        # Close temporary probe session cleanly if supported
        try:
            assert self.rpc
            self.rpc.call('session/close', {'sessionId': sid}, timeout=10)
            self.loaded_sessions.pop(sid, None)
        except Exception:
            pass
        # Scan synced local skills & builtin skills
        skills = []
        for base in (cfg.AGY_HOME / '.gemini' / 'config' / 'skills',
                     cfg.AGY_HOME / '.gemini' / 'antigravity-cli' / 'builtin' / 'skills'):
            if base.is_dir():
                for sk in base.glob('*/SKILL.md'):
                    skills.append({'name': sk.parent.name, 'path': str(sk), 'scope': 'user' if 'config' in str(base) else 'builtin', 'enabled': True})
        return {
            'connected': True,
            'exe': str(self.exe),
            'agentInfo': self.init_info.get('agentInfo') or {},
            'agentCapabilities': self.init_info.get('agentCapabilities') or {},
            'models': meta.get('models') or {},
            'modes': meta.get('modes') or {},
            'configOptions': meta.get('configOptions') or [],
            'skills': skills,
            'mcpServers': [],
        }

    def _apply_config(self, sid: str, meta: dict, model: str, thought: str, acp_mode: str) -> None:
        assert self.rpc
        opts_by_id = {o['id']: o for o in (meta.get('configOptions') or []) if isinstance(o, dict) and 'id' in o}
        base_model, eff_thought = self._split_model_and_thought(model, thought)
        # Set the mode on every turn before sending any prompt.
        if acp_mode:
            valid_modes = {o.get('value') for o in opts_by_id.get('mode', {}).get('options', [])}
            if valid_modes and acp_mode not in valid_modes:
                raise ModeError(f'当前 Antigravity 不支持所需的 {acp_mode} 权限模式，已停止请求。')
            try:
                res = self.rpc.call('session/set_config_option', {'sessionId': sid, 'configId': 'mode', 'value': acp_mode}, timeout=15)
            except Exception as exc:
                raise ModeError('Antigravity 权限模式设置失败，已停止请求。请检查客户端版本与授权。') from exc
            if not isinstance(res, dict) or not isinstance(res.get('configOptions'), list):
                raise ModeError('Antigravity 未返回权限配置，已停止请求。')
            meta['configOptions'] = res['configOptions']
            opts_by_id = {o['id']: o for o in meta['configOptions'] if isinstance(o, dict) and 'id' in o}
            if opts_by_id.get('mode', {}).get('currentValue') != acp_mode:
                raise ModeError('Antigravity 未确认所需权限模式，已停止请求。')
        # Always attempt to set model explicitly even if initial configOptions lacked 'model'
        if base_model or model:
            valid_models = {o['value'] for o in opts_by_id.get('model', {}).get('options', [])}
            candidates = []
            if valid_models:
                if base_model in valid_models:
                    candidates.append(base_model)
                if model in valid_models and model not in candidates:
                    candidates.append(model)
            else:
                if base_model:
                    candidates.append(base_model)
                if model and model not in candidates:
                    candidates.append(model)
            for target_model in candidates:
                try:
                    res = self.rpc.call('session/set_config_option', {'sessionId': sid, 'configId': 'model', 'value': target_model}, timeout=15)
                    if isinstance(res, dict) and res.get('configOptions'):
                        meta['configOptions'] = res['configOptions']
                        opts_by_id = {o['id']: o for o in meta['configOptions'] if isinstance(o, dict) and 'id' in o}
                    break
                except Exception:
                    continue
        # Set thought_level if supported by current model
        if eff_thought:
            valid_thoughts = {o['value'] for o in opts_by_id.get('thought_level', {}).get('options', [])}
            if not valid_thoughts or eff_thought in valid_thoughts:
                try:
                    res = self.rpc.call('session/set_config_option', {'sessionId': sid, 'configId': 'thought_level', 'value': eff_thought}, timeout=15)
                    if isinstance(res, dict) and res.get('configOptions'):
                        meta['configOptions'] = res['configOptions']
                except Exception:
                    pass

    def _run_turn_once(
        self,
        chat_id: str,
        session_id: str | None,
        prompt: str,
        images: list[Path],
        project_dir: str,
        model: str,
        thought: str,
        perm_cfg: dict,
        readonly_turn: bool,
        timeout_sec: int,
        on_event: Callable[[dict], None],
        cancel_ev: threading.Event,
        force_new: bool = False,
    ) -> dict:
        self.ensure_connected()
        assert self.rpc
        acp_mode, eff_cwd = self.gate.agy_acp_mode_and_cwd(perm_cfg, project_dir, readonly_turn)
        sid, meta = self.ensure_session(session_id, eff_cwd, force_new=force_new)
        self._apply_config(sid, meta, model, thought, acp_mode)

        ctx = {
            'chatId': chat_id,
            'sessionId': sid,
            'cwd': eff_cwd,
            'projectDir': project_dir,
            'permCfg': perm.default_permission_config() if readonly_turn else perm_cfg,
            'on_event': on_event,
            'text': '',
            'tools': {},
            'error': '',
        }
        with self._turn_lock:
            self._turns[sid] = ctx

        blocks: list[dict] = [{'type': 'text', 'text': prompt}]
        for im in images:
            p = Path(im)
            if p.is_file():
                mime = mimetypes.guess_type(str(p))[0] or 'image/png'
                b64 = base64.b64encode(p.read_bytes()).decode('ascii')
                blocks.append({'type': 'image', 'data': b64, 'mimeType': mime})

        on_event({'type': 'started', 'sessionId': sid, 'status': '正在思考'})

        fut: concurrent.futures.Future = concurrent.futures.Future()
        def _invoke():
            try:
                assert self.rpc
                res = self.rpc.call('session/prompt', {'sessionId': sid, 'prompt': blocks},
                                    timeout=(float(timeout_sec) if timeout_sec and timeout_sec > 0 else None))
                fut.set_result(res)
            except Exception as ex:
                fut.set_exception(ex)

        threading.Thread(target=_invoke, daemon=True).start()

        try:
            deadline = (time.monotonic() + timeout_sec) if timeout_sec and timeout_sec > 0 else None
            while not fut.done():
                if cancel_ev.is_set():
                    self.cancel(sid)
                    try:
                        fut.result(timeout=5)
                    except Exception:
                        pass
                    raise RuntimeError('本轮已打断')
                if deadline and time.monotonic() > deadline:
                    self.cancel(sid)
                    raise RuntimeError(f'Antigravity 任务超过设定时限（{timeout_sec} 秒），已中止')
                time.sleep(0.2)

            res = fut.result()
            if cancel_ev.is_set() or (isinstance(res, dict) and res.get('stopReason') == 'cancelled'):
                raise RuntimeError('本轮已打断')
            if ctx['error']:
                raise RuntimeError(ctx['error'])
            return {
                'sessionId': sid,
                'text': ctx['text'].strip(),
                'tools': list(ctx['tools'].values()),
                'usage': (res or {}).get('usage') if isinstance(res, dict) else {},
                'protocol': 'agy-acp',
            }
        finally:
            with self._turn_lock:
                self._turns.pop(sid, None)

    def run_turn(
        self,
        chat_id: str,
        session_id: str | None,
        prompt: str,
        images: list[Path],
        project_dir: str,
        model: str,
        thought: str,
        perm_cfg: dict,
        readonly_turn: bool,
        timeout_sec: int,
        on_event: Callable[[dict], None],
        cancel_ev: threading.Event,
    ) -> dict:
        res = self._run_turn_once(
            chat_id, session_id, prompt, images, project_dir, model, thought,
            perm_cfg, readonly_turn, timeout_sec, on_event, cancel_ev, force_new=False
        )
        txt = res.get('text', '')
        # Detect ACP executor init failure returned as text (typically after transient network EOF at session/new)
        if ('plan model not specified' in txt or 'failed to construct executor' in txt) and not res.get('tools') and not cancel_ev.is_set():
            old_sid = res.get('sessionId')
            if old_sid:
                self.loaded_sessions.pop(old_sid, None)
            on_event({'type': 'status', 'status': '检测到模型未就绪，正在重建 Antigravity 会话重试'})
            # Restart ACP process cleanly so its model cache re-fetches cleanly
            self.close()
            time.sleep(1.2)
            res = self._run_turn_once(
                chat_id, None, prompt, images, project_dir, model, thought,
                perm_cfg, readonly_turn, timeout_sec, on_event, cancel_ev, force_new=True
            )
            txt2 = res.get('text', '')
            if 'plan model not specified' in txt2 or 'failed to construct executor' in txt2:
                self.loaded_sessions.pop(res.get('sessionId', ''), None)
                raise RuntimeError('Antigravity 连接模型服务时遇到网络中断（未能加载可用模型），请检查客户端登录状态和网络连接后重试。')
        return res

    def cancel(self, session_id: str) -> None:
        if not self.rpc or not self.rpc.alive or not session_id:
            return
        try:
            self.rpc.notify('session/cancel', {'sessionId': session_id})
        except Exception:
            pass

    def close(self) -> None:
        with self._lock:
            if self.rpc:
                self.rpc.close()
                self.rpc = None
            self.initialized = False
            self.loaded_sessions.clear()


class LegacyCliFallback:
    """Preserved 1.x CLI execution path used only on official protocol failure, with explicit notification."""

    def run(
        self,
        who: str,
        prompt: str,
        images: list[Path],
        project_dir: str,
        model: str,
        perm_cfg: dict,
        readonly_turn: bool,
        timeout_sec: int,
        on_event: Callable[[dict], None],
        cancel_ev: threading.Event,
    ) -> dict:
        mode, rules = perm.effective_profile(perm_cfg, who)
        deny_write = (mode == 'chat') or readonly_turn or (rules.get('file_create') == 'deny' and rules.get('file_modify') == 'deny')
        deny_exec = (mode in ('chat', 'project_rw')) or readonly_turn or (rules.get('shell_exec') == 'deny' and rules.get('runtime_exec') == 'deny')
        cwd = str(cfg.CHAT_EMPTY_DIR) if mode == 'chat' else project_dir
        job = _make_job()
        if who == cfg.COD:
            exe = cfg.detect_codex_exe()
            if not exe:
                raise RuntimeError('回退失败：未找到 codex.exe')
            sb = 'read-only' if deny_write else 'workspace-write'
            args = [str(exe), 'exec', '--skip-git-repo-check', '--ephemeral', '--sandbox', sb, '-C', cwd, '--json']
            if model:
                args += ['--model', model]
            for im in images:
                if Path(im).is_file():
                    args += ['-i', str(im)]
            args += ['-']
            payload = prompt
            env = cfg.codex_env()
        else:
            exe = cfg.detect_agy_exe()
            if not exe:
                raise RuntimeError('回退失败：未找到 agy.exe')
            ag_mode = 'plan' if deny_write else ('accept-edits' if deny_exec else 'auto')
            deny_list = []
            if deny_exec:
                deny_list.append('command(*)')
            if deny_write:
                deny_list.append('write_file(*)')
            if mode == 'chat':
                deny_list.append('read_file(*)')
            args = [str(exe), '--no-server', '--input-format', 'stream-json', '--output-format', 'stream-json',
                    '--mode', ag_mode, '--log-file', str(cfg.V2_LOGS / 'agy-fallback.log')]
            if deny_list:
                args += ['--settings', cfg.pack({'permissions': {'deny': deny_list}})]
            if model:
                args += ['--model', model]
            if timeout_sec and timeout_sec > 0:
                args += ['--print-timeout', f'{timeout_sec}s']
            payload = cfg.pack({'event': 'user', 'message': {'content': prompt}}) + '\n'
            env = cfg.agy_env()

        proc = sp.Popen(args, cwd=cwd, env=env, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL, creationflags=sp.CREATE_NO_WINDOW)
        assigned = bool(job and _K.AssignProcessToJobObject(job, int(proc._handle)))

        def _watch():
            deadline = (time.monotonic() + timeout_sec) if timeout_sec and timeout_sec > 0 else None
            while proc.poll() is None:
                if cancel_ev.is_set() or (deadline and time.monotonic() > deadline):
                    if assigned and job:
                        _K.TerminateJobObject(job, 1)
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    break
                time.sleep(0.2)

        threading.Thread(target=_watch, daemon=True).start()
        try:
            assert proc.stdin and proc.stdout
            proc.stdin.write(payload.encode('utf8'))
            proc.stdin.close()
            partial = ''
            final = ''
            error = ''
            for line in proc.stdout:
                try:
                    j = json.loads(line)
                except Exception:
                    continue
                if who == cfg.COD:
                    if j.get('type') == 'item.completed' and j.get('item', {}).get('type') == 'agent_message':
                        final = j['item']['text']
                        on_event({'type': 'delta', 'text': final})
                    elif j.get('type') == 'turn.failed':
                        error = str(j.get('error', ''))
                else:
                    if j.get('event') == 'step_update':
                        part = j['step_update']
                        if part.get('step_type') == 'agent_response' and part.get('text_delta'):
                            partial += part['text_delta']
                            on_event({'type': 'delta', 'text': partial})
                    elif j.get('event') == 'result':
                        info = j['result']
                        final = info.get('response', '') or partial
                        if info.get('status') == 'ERROR':
                            error = str(info.get('error') or '请求未完成')
            rc = proc.wait()
            if cancel_ev.is_set():
                raise RuntimeError('本轮已打断')
            if rc or error or not (final or partial).strip():
                raise RuntimeError(f'{who} CLI 回退执行失败 (code={rc}) {error}')
            return {'text': (final or partial).strip(), 'tools': [], 'protocol': 'legacy-cli-fallback'}
        finally:
            if job:
                _K.CloseHandle(job)
