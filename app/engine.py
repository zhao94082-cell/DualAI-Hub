# -*- coding: utf-8 -*-
"""Dual AI Collaboration Hub 2.0 Backend Engine.
Communicates with Desktop.cs WebView2 over UTF-8 JSON-Lines stdin/stdout."""
from __future__ import annotations
import json, os, queue, re, subprocess as sp, sys, threading, time
from pathlib import Path
from typing import Any

# Ensure local stage/app modules take priority
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_store as cfg
import permissions as perm
import protocols as proto
import versions as ver
import capabilities as caps
import collaboration as collab

os.chdir(cfg.ROOT)


def emit(kind: str, **kw) -> None:
    try:
        payload = dict(kw)
        payload['event'] = kind
        sys.stdout.buffer.write((cfg.pack(payload) + '\n').encode('utf8'))
        sys.stdout.buffer.flush()
    except Exception:
        pass


class CollaborationEngine:
    def __init__(self):
        self.v2_settings = cfg.load_v2_settings()
        self.gate = perm.PermissionGate(emit)
        self.codex = proto.CodexAppServerClient(self.gate)
        self.agy = proto.AgyAcpClient(self.gate)
        self.fallback = proto.LegacyCliFallback()
        self.locks = ver.ProjectLockManager()

        self.rooms = collab.load_all_history(self.v2_settings)
        self.s = collab.new_chat(self.v2_settings)
        self.q: queue.Queue = queue.Queue()
        self.polling_models = False
        self.polling_caps = False

        # Active step execution state (supports 1 serial worker OR 2 parallel workers!)
        self.active_step_id = ''
        self.active_workers: dict[str, dict] = {}  # who -> {'cancel': Event, 'status': str, 'stream': str, 'tools': list, 'plan': list, 'started': float, 'tag': str, 'token': str}
        self._worker_lock = threading.Lock()
        self.last_caps_report: dict | None = None

    def is_busy(self) -> bool:
        with self._worker_lock:
            return bool(self.active_workers)

    def save_current(self) -> None:
        s = self.s
        if s.get('legacy') or not s['messages']:
            return
        d = cfg.root_dir('chats', s['id'])
        s['updated'] = cfg.now_iso()
        cfg.atomic_write(d / 'chat.json', cfg.pack(s))
        cfg.atomic_write(d / '对话.md', collab.render_transcript(s))
        self.rooms[s['id']] = s

    def _public_message(self, m: dict) -> dict:
        return {k: v for k, v in m.items() if k not in ('material',)}

    def _public_workers(self) -> dict:
        with self._worker_lock:
            return {
                who: {
                    'who': who,
                    'tag': w['tag'],
                    'status': w['status'],
                    'stream': w['stream'],
                    'tools': w['tools'],
                    'plan': w['plan'],
                    'started': w['started'],
                    'protocol': w.get('protocol', ''),
                }
                for who, w in self.active_workers.items()
            }

    def _chat_is_protected(self, cid: str, chat_obj: dict | None = None) -> str:
        """Returns non-empty reason string if chat cannot be safely deleted right now."""
        if cid == self.s.get('id') and self.is_busy():
            return '该对话正在运行中，请先停止任务后再删除'
        if self.gate.has_pending_for_chat(cid):
            return '该对话正在等待权限授权，请先处理或停止后再删除'
        obj = chat_obj if chat_obj is not None else self.rooms.get(cid)
        if obj and obj.get('pending'):
            return '该对话存在排队或暂停中的任务，请先停止任务后再删除'
        return ''

    def _delete_one_chat(self, cid: str) -> tuple[bool, str, bool]:
        """Validate protection, delete exclusive chat storage, purge in-memory indexes.
        Returns (ok, reason_or_msg, switched_to_new)."""
        cid = str(cid or '').strip()
        target = self.rooms.get(cid)
        if target is None:
            return False, '对话不存在或已被删除', False
        reason = self._chat_is_protected(cid, target)
        if reason:
            return False, reason, False

        sessions = target.get('sessions') or {}
        co_tid = sessions.get('codexThreadId') or ''
        ag_sid = sessions.get('agySessionId') or ''
        # Close active ACP session handle first so local sqlite files can be cleanly unlinked
        if ag_sid:
            if ag_sid in self.agy.loaded_sessions and self.agy.rpc and self.agy.rpc.alive:
                try:
                    self.agy.rpc.call('session/close', {'sessionId': ag_sid}, timeout=6)
                except Exception:
                    pass
            self.agy.loaded_sessions.pop(ag_sid, None)
        if co_tid:
            self.codex.loaded_threads.discard(co_tid)

        # Only clean isolated local Antigravity session files if no other surviving chat references ag_sid
        shared_ag = bool(ag_sid and any(
            k != cid and ((v.get('sessions') or {}).get('agySessionId') == ag_sid)
            for k, v in self.rooms.items()
        ))

        # Delete all local chat-associated files (preserving project outputs like ppt/docx/txt & backups)
        collab.delete_chat_storage(cid, agy_session_id=ag_sid, clean_agy_session=(bool(ag_sid) and not shared_ag))

        # Clean in-memory references without touching standalone clients' C-drive native histories
        self.rooms.pop(cid, None)
        self.gate.reset_session(cid)

        switched = False
        if self.s.get('id') == cid:
            self.s = collab.new_chat(self.v2_settings)
            switched = True
        return True, '已永久删除', switched

    def render(self) -> None:
        s = self.s
        history = [
            {
                'id': x['id'], 'title': x['title'], 'mode': x['options'].get('mode', 'E'),
                'updated': x['updated'], 'legacy': x.get('legacy', False),
                'paused': bool(x.get('paused') and x.get('pending')),
                'protected': bool(self._chat_is_protected(x['id'], x)),
            }
            for x in sorted(self.rooms.values(), key=lambda o: o.get('updated', ''), reverse=True)
        ]
        workers = self._public_workers()
        chat_view = {
            **s,
            'project': s.get('project') or str(cfg.DEFAULT_PROJECT),
            'messages': [self._public_message(m) for m in s['messages']],
        }
        # Legacy single-stream string for compatibility + rich workers map for v2 UI
        first_stream = next((w['stream'] for w in workers.values() if w['stream']), '')
        emit(
            'state',
            history=history,
            chat=chat_view,
            active=bool(workers),
            workers=workers,
            stream=first_stream,
            permissionItems=perm.PERMISSION_ITEMS,
            v2Settings=self.v2_settings,
        )

    def stop_worker(self, who: str | None = None, clear_queue: bool = True) -> None:
        with self._worker_lock:
            targets = [who] if who else list(self.active_workers.keys())
            for w_name in targets:
                w = self.active_workers.get(w_name)
                if w:
                    w['cancel'].set()
                    w['status'] = '正在停止'
        if who:
            self.gate.cancel_all_for_chat(self.s['id'], who=who)
        if clear_queue:
            self.gate.cancel_all_for_chat(self.s['id'])
            self.s['pending'] = []
            self.s['paused'] = False
            self.active_step_id = ''

    def _launch_next(self) -> None:
        s = self.s
        if self.is_busy() or not s['pending'] or s['paused']:
            self.render()
            return

        # Skip any already-completed task IDs (restart idempotency)
        done_ids = set(s.get('completedTasks') or [])
        while s['pending']:
            head = s['pending'][0]
            if head.get('id') in done_ids:
                s['pending'].pop(0)
                continue
            break
        if not s['pending']:
            s['paused'] = False
            self.save_current()
            self.render()
            return

        step = s['pending'][0]
        step_id = step.get('id') or cfg.uid(10)
        step['id'] = step_id
        self.active_step_id = step_id

        tasks = step['tasks'] if step.get('parallel') else [step]
        if step.get('parallel'):
            tasks = [task for task in tasks if task.get('id') not in done_ids]
            if not tasks:
                s['pending'].pop(0)
                self.active_step_id = ''
                self.save_current()
                return self._launch_next()
        batch_id = s.get('batch', '')
        chat_snapshot = json.loads(json.dumps(s, ensure_ascii=False))

        with self._worker_lock:
            for t in tasks:
                who = t['who']
                self.active_workers[who] = {
                    'who': who,
                    'stepId': step_id,
                    'taskId': t.get('id', cfg.uid(8)),
                    'tag': t.get('tag', ''),
                    'status': '正在连接官方协议',
                    'stream': '',
                    'tools': [],
                    'plan': [],
                    'started': time.time(),
                    'cancel': threading.Event(),
                    'token': cfg.uid(10),
                    'protocol': 'codex-app-server' if who == cfg.COD else 'agy-acp',
                }

        self.render()

        for t in tasks:
            who = t['who']
            with self._worker_lock:
                w_ctx = self.active_workers[who]
            threading.Thread(
                target=self._run_single_task,
                args=(chat_snapshot, step_id, t, w_ctx['token'], w_ctx['cancel'], batch_id, bool(step.get('parallel'))),
                daemon=True,
                name=f'worker-{who}',
            ).start()

    def _run_single_task(
        self,
        chat_snap: dict,
        step_id: str,
        task: dict,
        token: str,
        cancel_ev: threading.Event,
        batch_id: str,
        is_parallel: bool,
    ) -> None:
        who = task['who']
        tag = task.get('tag', '')
        readonly_turn = bool(task.get('readonly'))
        project_dir = chat_snap.get('project') or str(cfg.DEFAULT_PROJECT)
        perm_cfg = chat_snap['permissions']
        opts = chat_snap['options']
        timeout_sec = int(opts.get('timeoutSeconds', 0))
        mode, rules = perm.effective_profile(perm_cfg, who)
        can_write = (mode != 'chat') and (not readonly_turn) and (rules.get('file_create') != 'deny' or rules.get('file_modify') != 'deny')

        def on_event(ev: dict) -> None:
            etype = ev.get('type')
            with self._worker_lock:
                w = self.active_workers.get(who)
                if not w or w['token'] != token:
                    return
                if etype == 'delta':
                    w['stream'] = ev.get('text', '')
                elif etype == 'status':
                    w['status'] = ev.get('status', w['status'])
                elif etype == 'started':
                    w['status'] = ev.get('status', '正在思考')
                elif etype == 'tool':
                    tool = ev.get('tool') or {}
                    if ev.get('status'):
                        w['status'] = ev['status']
                    existing = next((i for i, x in enumerate(w['tools']) if x.get('id') == tool.get('id')), None)
                    if existing is None:
                        w['tools'].append(dict(tool))
                    else:
                        w['tools'][existing] = dict(tool)
                elif etype == 'plan':
                    w['plan'] = ev.get('plan') or []
            emit('workerEvent', who=who, stepId=step_id, payload=ev)

        tracker: ver.TurnFileTracker | None = None
        lock_acquired = False
        fallback_notice = ''
        try:
            # Write coordination lock: serialize writes on the same project directory to prevent conflicts
            if rules.get('file_read') == 'ask':
                decision = self.gate.evaluate(
                    chat_snap['id'], who, perm_cfg, 'read', '读取工作目录与生成快照',
                    paths=[project_dir], purpose='本轮将读取项目文件以追踪变更，并可能为可写任务创建备份。',
                    project_dir=project_dir,
                )
                if decision == 'deny' or cancel_ev.is_set():
                    raise RuntimeError('未获授权读取工作目录，本轮已停止')
            if can_write and is_parallel:
                on_event({'type': 'status', 'status': '正在等待文件写锁协调'})
                lock_acquired = self.locks.acquire_write(project_dir, who, timeout=180.0)
                if not lock_acquired:
                    raise RuntimeError('等待项目写入锁超时，另一方仍在写入中')
            elif can_write:
                lock_acquired = self.locks.acquire_write(project_dir, who, timeout=30.0)

            if can_write and not lock_acquired:
                raise RuntimeError('未取得项目写锁，已暂停任务')
            if cancel_ev.is_set():
                raise RuntimeError('已打断')
            if mode != 'chat':
                ver.validate_project_dir(project_dir)
                try:
                    tracker = ver.TurnFileTracker(project_dir, chat_snap['id'], who, writable=can_write)
                    tracker.begin()
                except Exception as exc:
                    tracker = None
                    if can_write:
                        raise RuntimeError('无法建立工作目录快照，已暂停写入') from exc

            sessions = chat_snap.get('sessions') or {}
            if who == cfg.COD:
                tid = sessions.get('codexThreadId') or ''
                has_native = bool(tid and tid in self.codex.loaded_threads)
                prompt, images = collab.build_turn_prompt(chat_snap, who, task, has_native, self.gate)
                model = opts.get('codex', '')
                effort = opts.get('codexEffort', 'high')
                try:
                    res = self.codex.run_turn(
                        chat_id=chat_snap['id'], thread_id=tid or None, prompt=prompt, images=images,
                        project_dir=project_dir, model=model, effort=effort, perm_cfg=perm_cfg,
                        readonly_turn=readonly_turn, timeout_sec=timeout_sec, on_event=on_event, cancel_ev=cancel_ev,
                    )
                    new_sid = res.get('threadId', '')
                except Exception as ex:
                    if cancel_ev.is_set() or '已打断' in str(ex) or '超过设定时限' in str(ex):
                        raise
                    # Do not blindly re-run via CLI fallback if tools already ran (avoid duplicate side effects)
                    with self._worker_lock:
                        had_tools = bool((self.active_workers.get(who) or {}).get('tools'))
                    if isinstance(ex, proto.ModeError) or had_tools or os.environ.get('DUALAI_CLI_FALLBACK') != '1':
                        raise
                    # Official protocol failed -> explicit fallback to legacy codex exec
                    fallback_notice = f'Codex App Server 异常（{str(ex)[:120]}），已自动回退至旧版 CLI 执行'
                    emit('protocolFallback', who=who, reason=fallback_notice)
                    on_event({'type': 'status', 'status': '已回退至旧版 CLI 执行'})
                    prompt_full, images_full = collab.build_turn_prompt(chat_snap, who, task, False, self.gate)
                    res = self.fallback.run(
                        who=who, prompt=prompt_full, images=images_full, project_dir=project_dir,
                        model=model, perm_cfg=perm_cfg, readonly_turn=readonly_turn,
                        timeout_sec=timeout_sec, on_event=on_event, cancel_ev=cancel_ev,
                    )
                    new_sid = tid
            else:
                sid = sessions.get('agySessionId') or ''
                has_native = bool(sid and sid in self.agy.loaded_sessions)
                prompt, images = collab.build_turn_prompt(chat_snap, who, task, has_native, self.gate)
                model = opts.get('agy', '')
                thought = opts.get('agyThought', 'high')
                try:
                    res = self.agy.run_turn(
                        chat_id=chat_snap['id'], session_id=sid or None, prompt=prompt, images=images,
                        project_dir=project_dir, model=model, thought=thought, perm_cfg=perm_cfg,
                        readonly_turn=readonly_turn, timeout_sec=timeout_sec, on_event=on_event, cancel_ev=cancel_ev,
                    )
                    new_sid = res.get('sessionId', '')
                except Exception as ex:
                    if cancel_ev.is_set() or '已打断' in str(ex) or '超过设定时限' in str(ex):
                        raise
                    # Do not blindly re-run via CLI fallback if tools already ran (avoid duplicate side effects)
                    with self._worker_lock:
                        had_tools = bool((self.active_workers.get(who) or {}).get('tools'))
                    if isinstance(ex, proto.ModeError) or had_tools or os.environ.get('DUALAI_CLI_FALLBACK') != '1':
                        raise
                    fallback_notice = f'Antigravity ACP 异常（{str(ex)[:120]}），已自动回退至旧版 CLI 执行'
                    emit('protocolFallback', who=who, reason=fallback_notice)
                    on_event({'type': 'status', 'status': '已回退至旧版 CLI 执行'})
                    prompt_full, images_full = collab.build_turn_prompt(chat_snap, who, task, False, self.gate)
                    res = self.fallback.run(
                        who=who, prompt=prompt_full, images=images_full, project_dir=project_dir,
                        model=model, perm_cfg=perm_cfg, readonly_turn=readonly_turn,
                        timeout_sec=timeout_sec, on_event=on_event, cancel_ev=cancel_ev,
                    )
                    new_sid = sid

            if cancel_ev.is_set():
                raise RuntimeError('已打断')
            changes = tracker.finish() if tracker else []
            self.q.put({
                'op': '_worker_done',
                'chatId': chat_snap['id'],
                'stepId': step_id,
                'taskId': task.get('id', ''),
                'who': who,
                'tag': tag,
                'token': token,
                'batch': batch_id,
                'seenCount': len(chat_snap.get('messages') or []),
                'model': model,
                'protocol': res.get('protocol', ''),
                'sessionId': new_sid,
                'text': res.get('text') or '（已完成操作，无额外正文输出）',
                'tools': res.get('tools') or [],
                'changes': changes,
                'fallbackNotice': fallback_notice,
            })
        except Exception as ex:
            changes = []
            if tracker:
                try:
                    changes = tracker.finish()
                except Exception:
                    pass
            self.q.put({
                'op': '_worker_failed',
                'taskId': task.get('id', ''),
                'chatId': chat_snap['id'],
                'stepId': step_id,
                'who': who,
                'tag': tag,
                'token': token,
                'cancelled': cancel_ev.is_set() or '已打断' in str(ex),
                'error': str(ex)[:400],
                'changes': changes,
            })
        finally:
            if lock_acquired:
                self.locks.release_write(project_dir)

    def _finish_worker_slot(self, event: dict) -> bool:
        # A stale completion must never modify a newer session or queue.
        with self._worker_lock:
            worker = self.active_workers.get(event['who'])
            if not worker or worker['token'] != event['token'] or worker['stepId'] != event['stepId']:
                return False
            self.active_workers.pop(event['who'])
            if worker['cancel'].is_set():
                event['cancelled'] = True
        return True

    def _record_result(self, x: dict) -> None:
        s = self.s
        if x['chatId'] != s['id'] or not self._finish_worker_slot(x):
            return
        head = s['pending'][0] if s['pending'] else {}
        current = head.get('id') == x['stepId']
        cancelled = x.get('cancelled', False)
        if current and x['op'] == '_worker_done' and not cancelled:
            if x.get('sessionId'):
                key = 'codexThreadId' if x['who'] == cfg.COD else 'agySessionId'
                s.setdefault('sessions', {})[key] = x['sessionId']
            if x.get('fallbackNotice'):
                s['messages'].append(collab.make_msg('note', x['fallbackNotice']))
            tag = x['tag'] if x['batch'] == s.get('batch') else (x['tag'] + ' · 插话前发起')
            s['messages'].append(collab.make_msg(
                x['who'], x['text'], tag=tag, batch=x['batch'], model=x.get('model', ''),
                protocol=x.get('protocol', ''), tools=x.get('tools', []), changes=x.get('changes', []),
                seenCount=x.get('seenCount', len(s['messages'])),
            ))
        elif current and not cancelled:
            s['messages'].append(collab.make_msg('note', f"{x['who']} 执行未完成：{x['error']}。检查已产生的变更后可继续重试。", changes=x.get('changes', [])))
            s['paused'] = True
        elif current:
            s['messages'].append(collab.make_msg('note', f"{x['who']} 已停止。", changes=x.get('changes', [])))

        done = s.setdefault('completedTasks', [])
        if current and (cancelled or x['op'] == '_worker_done') and x.get('taskId'):
            done.append(x['taskId'])
        if not self.is_busy():
            self.active_step_id = ''
            if current and all(t.get('id') in done for t in head.get('tasks', [head])):
                if head.get('parallel'):
                    done.append(head['id'])
                s['pending'].pop(0)
                if not s['pending']:
                    s['paused'] = False
        self.save_current()
        self._launch_next()

    def handle(self, x: dict) -> None:
        s = self.s
        op = x.get('op', '')

        if op == 'hello':
            emit('models', **caps.build_model_catalog(self.codex, self.agy, refresh=False, cwd=s.get('project')))
            self.render()
            return

        if op == 'refreshModels':
            if self.polling_models:
                return
            self.polling_models = True
            proj = str(cfg.CHAT_EMPTY_DIR)
            def _fetch():
                try:
                    cat = caps.build_model_catalog(self.codex, self.agy, refresh=True, cwd=proj)
                except Exception:
                    cat = {'failed': True}
                self.q.put({'op': '_models', 'catalog': cat})
            threading.Thread(target=_fetch, daemon=True).start()
            return

        if op == '_models':
            self.polling_models = False
            emit('models', **x['catalog'], refreshed=True)
            return

        if op == 'getCapabilities':
            if self.polling_caps:
                return
            self.polling_caps = True
            proj = str(cfg.CHAT_EMPTY_DIR)
            def _scan():
                try:
                    rep = caps.collect_capabilities_report(self.codex, self.agy, proj)
                except Exception as ex:
                    rep = {'error': str(ex)[:260]}
                self.q.put({'op': '_capabilities', 'report': rep})
            threading.Thread(target=_scan, daemon=True).start()
            return

        if op == '_capabilities':
            self.polling_caps = False
            self.last_caps_report = x['report']
            emit('capabilities', report=x['report'])
            return

        if op == 'permissionReply':
            self.gate.resolve(str(x.get('id', '')), str(x.get('decision', 'deny')))
            return

        if op == 'savePermissions':
            if self.is_busy():
                raise ValueError('请先停止当前任务，再修改权限。')
            pc = perm.normalize_permission_config(x.get('permissions'))
            if pc != s.get('permissions'):
                self.gate.reset_session(s['id'])
                s['sessions'] = {'codexThreadId': '', 'agySessionId': ''}
            s['permissions'] = pc
            # Keep legacy writable boolean synced
            m_co, _ = perm.effective_profile(pc, cfg.COD)
            m_ag, _ = perm.effective_profile(pc, cfg.AG)
            s['options']['writable'] = (m_co != 'chat' or m_ag != 'chat')
            if x.get('asDefault', False):
                self.v2_settings['permissions'] = pc
                cfg.save_v2_settings(self.v2_settings)
            if not s.get('legacy'):
                self.save_current()
            self.render()
            emit('notice', text='权限配置已保存并立即生效')
            return

        if op == 'saveSettings':
            st = x.get('settings') or {}
            for k in ('codexModel', 'codexEffort', 'agyModel', 'agyThought', 'timeoutSeconds', 'maxAutoTurns', 'sharedMemory'):
                if k in st:
                    self.v2_settings[k] = st[k]
            cfg.save_v2_settings(self.v2_settings)
            # Apply to current chat too
            s['options']['codex'] = self.v2_settings.get('codexModel', '')
            s['options']['codexEffort'] = self.v2_settings.get('codexEffort', 'high')
            s['options']['agy'] = self.v2_settings.get('agyModel', '')
            s['options']['agyThought'] = self.v2_settings.get('agyThought', 'high')
            s['options']['timeoutSeconds'] = int(self.v2_settings.get('timeoutSeconds', 0))
            if 'sharedMemory' in st:
                s['sharedMemory'] = str(st['sharedMemory'])[:8000]
            if not s.get('legacy'):
                self.save_current()
            self.render()
            emit('notice', text='模型、推理强度与任务设置已保存')
            return

        if op == 'saveMemory':
            mem = str(x.get('memory', ''))[:8000]
            s['sharedMemory'] = mem
            if x.get('asDefault'):
                self.v2_settings['sharedMemory'] = mem
                cfg.save_v2_settings(self.v2_settings)
            if not s.get('legacy'):
                self.save_current()
            self.render()
            emit('notice', text='研究背景与偏好记忆已更新')
            return

        if op == 'compact':
            if self.is_busy():
                raise ValueError('请等待当前发言完成后再压缩上下文。')
            summary = collab.compact_local_history(s)
            notes = ['已完成本地上下文摘要整理']
            tid = (s.get('sessions') or {}).get('codexThreadId')
            if tid:
                try:
                    self.codex.compact(tid)
                    notes.append('已触发 Codex 原生会话压缩')
                except Exception:
                    pass
            s['messages'].append(collab.make_msg('note', '；'.join(notes)))
            self.save_current()
            self.render()
            emit('notice', text='上下文已压缩整理')
            return

        if op == 'steer':
            txt = str(x.get('text', '')).strip()
            who = x.get('who') or cfg.COD
            if not txt:
                return
            ok = False
            if who == cfg.COD:
                tid = (s.get('sessions') or {}).get('codexThreadId')
                if tid:
                    ok = self.codex.steer(tid, txt)
            if ok:
                s['messages'].append(collab.make_msg('note', f'已向 {who} 实时追加指令：{txt[:120]}'))
                self.save_current()
                self.render()
                emit('notice', text=f'已向 {who} 追加指令')
            else:
                emit('notice', text=f'{who} 当前不支持原生中途注入，已为你转为下一轮优先指令')
                s['pending'].insert(1 if s['pending'] else 0, {'id': cfg.uid(10), 'who': who, 'tag': '追加要求', 'customPrompt': txt, 'readonly': False})
                self.save_current()
                self.render()
            return

        if op == 'stopOne':
            who = x.get('who')
            if who in (cfg.COD, cfg.AG):
                self.stop_worker(who=who, clear_queue=False)
                emit('notice', text=f'正在停止 {who}，另一方继续工作')
                self.render()
            return

        if op == 'stop':
            if s['pending'] or self.is_busy():
                self.stop_worker(who=None, clear_queue=True)
                s['messages'].append(collab.make_msg('note', '已打断当前任务，未完成的回复不会进入后续讨论。'))
                self.save_current()
            self.render()
            return

        if op == 'pause':
            if self.is_busy():
                s['paused'] = not s['paused']
                self.save_current()
                self.render()
            return

        if op == 'resume':
            if not self.is_busy() and s['pending']:
                s['paused'] = False
                self.save_current()
                self._launch_next()
            return

        if op in ('_worker_done', '_worker_failed'):
            self._record_result(x)
            return

        if op in ('locate', 'openFile'):
            f = Path(str(x.get('path', '')))
            if not f.is_absolute() or not f.exists():
                raise ValueError('文件已移动或不存在：' + str(f))
            if op == 'locate':
                sp.Popen([str(Path(os.environ['WINDIR']) / 'explorer.exe'), '/select,', str(f)], cwd=cfg.ROOT)
            else:
                os.startfile(str(f))
            return

        if op == 'listVersions':
            items = ver.list_file_versions(path_str=x.get('path'), project_dir=s.get('project'))
            emit('versionsList', path=x.get('path') or '', versions=items)
            return

        if op == 'restoreVersion':
            if self.is_busy():
                raise ValueError('任务运行中，请先停止任务再恢复。')
            if not isinstance(x.get('expectedCurrentSha'), str):
                raise ValueError('请刷新版本列表后重试。')
            res = ver.restore_file_version(
                path_str=str(x['path']),
                target_sha=str(x['sha']),
                expected_current_sha=x.get('expectedCurrentSha'),
                allowed_project=s.get('project') or str(cfg.DEFAULT_PROJECT),
            )
            s['messages'].append(collab.make_msg('note', f"已按你的确认将文件恢复至历史版本：{res['path']}（恢复前版本已自动备份）"))
            self.save_current()
            emit('versionRestored', result=res)
            self.render()
            return

        if op in ('project', 'defaultProject', 'openProject', 'openBackup'):
            try:
                current = ver.validate_project_dir(s.get('project') or cfg.DEFAULT_PROJECT)
            except ValueError:
                if op == 'openProject':
                    raise
                current = ver.validate_project_dir(cfg.DEFAULT_PROJECT)
            if op == 'openProject':
                os.startfile(str(current))
                return
            if op == 'openBackup':
                os.startfile(str(cfg.BACKUPS_DIR))
                return
            if self.is_busy() or s['pending']:
                raise ValueError('请先停止本轮任务，再切换工作目录。')
            dest = ver.choose_directory_dialog(current) if op == 'project' else str(cfg.DEFAULT_PROJECT)
            if dest:
                self.gate.reset_session(s['id'])
                s['project'] = dest
                # Reset live native session bindings only if directory changes so agents pick up new cwd
                s['sessions'] = {'codexThreadId': '', 'agySessionId': ''}
                emit('projectChanged', path=dest)
                if not s.get('legacy'):
                    self.save_current()
            self.render()
            return

        if op == 'search':
            key = str(x.get('query', '')).strip().casefold()
            ids = [
                k for k, v in self.rooms.items()
                if key in v.get('title', '').casefold() or any(key in m.get('text', '').casefold() for m in v.get('messages', []))
            ]
            emit('matches', query=x.get('query', ''), ids=ids)
            return

        if op in ('new', 'load'):
            if self.is_busy():
                raise ValueError('请先停止当前运行中的 AI 任务，再切换对话。')
            self.s = collab.new_chat(self.v2_settings) if op == 'new' else self.rooms[x['id']]
            self.render()
            return

        if op == 'rename':
            target_id = str(x.get('id') or '').strip()
            target = self.rooms.get(target_id) if target_id else s
            if not target or target.get('legacy') or not target.get('messages'):
                return
            title = str(x.get('title', '')).strip()[:60]
            if title:
                target['title'] = title
                target['updated'] = cfg.now_iso()
                d = cfg.root_dir('chats', target['id'])
                cfg.atomic_write(d / 'chat.json', cfg.pack(target))
                cfg.atomic_write(d / '对话.md', collab.render_transcript(target))
                self.rooms[target['id']] = target
                if target['id'] == s['id']:
                    s['title'] = title
                    s['updated'] = target['updated']
                self.render()
            return

        if op in ('deleteChat', 'deleteChats'):
            raw_ids = [x.get('id')] if op == 'deleteChat' else (x.get('ids') or [])
            if not isinstance(raw_ids, list) or not raw_ids:
                raise ValueError('请先选择要删除的对话。')
            # Deduplicate while preserving order
            ids: list[str] = []
            seen: set[str] = set()
            for item in raw_ids:
                cid = str(item or '').strip()
                if cid and cid not in seen:
                    seen.add(cid)
                    ids.append(cid)
            deleted_ids: list[str] = []
            failed: list[dict] = []
            switched_new = False
            for cid in ids:
                title = (self.rooms.get(cid) or {}).get('title') or cid
                try:
                    ok, msg_txt, sw = self._delete_one_chat(cid)
                    if ok:
                        deleted_ids.append(cid)
                        if sw:
                            switched_new = True
                    else:
                        failed.append({'id': cid, 'title': title, 'reason': msg_txt})
                except Exception as ex:
                    failed.append({'id': cid, 'title': title, 'reason': str(ex)[:180]})
            emit('chatsDeleted', deletedIds=deleted_ids, failed=failed, switchedToNew=switched_new, batch=(op == 'deleteChats'))
            self.render()
            return

        if op == 'export':
            if not s['messages']:
                raise ValueError('对话为空')
            fmt = x.get('format', 'md')
            if fmt not in ('md', 'docx'):
                raise ValueError('不支持的导出格式')
            name = re.sub(r'[^\w\u3400-\u9fff-]', '_', s['title'])[:24] or '对话'
            dest = cfg.root_dir('outputs', 'chats', s['id']) / f"会话-{name}-{time.strftime('%Y%m%d-%H%M%S')}-{cfg.uid(4)}.{fmt}"
            if fmt == 'md':
                cfg.atomic_write(dest, collab.render_transcript(s))
            else:
                collab.export_docx_simple(dest, collab.render_transcript(s))
            emit('saved', path=str(dest))
            return

        if op == 'access':
            # Backward compatibility for simple toggle
            if self.is_busy() or s['pending']:
                return
            w = bool(x.get('writable'))
            pc = perm.normalize_permission_config(s.get('permissions'))
            pc['unified'] = True
            pc['mode'] = 'autonomous' if w else 'chat'
            pc['rules'] = perm.preset_matrix(pc['mode'])
            if pc != s.get('permissions'):
                self.gate.reset_session(s['id'])
                s['sessions'] = {'codexThreadId': '', 'agySessionId': ''}
            s['permissions'] = pc
            s['options']['writable'] = w
            if not s.get('legacy'):
                self.save_current()
            self.render()
            return

        if op == 'send':
            t = str(x.get('text', '')).strip()
            split_tasks = x.get('splitTasks') if isinstance(x.get('splitTasks'), dict) else None
            if not t and not (split_tasks and (split_tasks.get('codex') or split_tasks.get('agy'))):
                raise ValueError('请输入任务内容')
            if not t and split_tasks:
                t = f"【分别派发任务】\nCodex：{split_tasks.get('codex', '无')}\nAntigravity：{split_tasks.get('agy', '无')}"

            collab.validate_instruction(t, split_tasks)
            o = {**s['options'], **(x.get('options') or {})}
            if o.get('mode') not in ('A', 'B', 'C', 'D', 'E'):
                raise ValueError('无效的协作模式')
            if o.get('target') not in ('all', 'co', 'ag'):
                o['target'] = 'all'
            o['rounds'] = max(1, min(10, int(o.get('rounds', 1))))

            if s.get('legacy'):
                old = s
                s = collab.new_chat(self.v2_settings)
                s['project'] = old.get('project', str(cfg.DEFAULT_PROJECT))
                s['messages'] = old['messages'][:]
                s['title'] = '续聊 · ' + old['title'][:26]
                self.s = s

            # Validate project directory if not chat-only
            m_co, _ = perm.effective_profile(s['permissions'], cfg.COD)
            m_ag, _ = perm.effective_profile(s['permissions'], cfg.AG)
            if m_co != 'chat' or m_ag != 'chat':
                ver.validate_project_dir(s.get('project') or cfg.DEFAULT_PROJECT)

            att = collab.process_attachments(s['id'], x.get('files') or [], include_paths=(m_co != 'chat' and m_ag != 'chat'))
            interrupt = bool(x.get('interrupt', False))
            busy = self.is_busy()
            if interrupt and (busy or s['pending']):
                self.stop_worker(who=None, clear_queue=True)
                s['messages'].append(collab.make_msg('note', '已打断，按新消息重新执行。'))
                busy = False

            if not s['messages']:
                s['title'] = re.sub(r'\s+', ' ', t)[:36]
            s['options'] = o
            s['batch'] = cfg.uid(12)
            s['paused'] = False

            plan, route_tag = collab.build_task_plan(o, t, split_tasks=split_tasks, max_turns=int(self.v2_settings.get('maxAutoTurns', 12)))
            s['messages'].append(collab.make_msg(
                'user', t, batch=s['batch'],
                tag=('插话 · ' if busy else '') + route_tag,
                files=att['names'], material=att['material'], pictures=att['images'],
            ))

            if busy:
                s['pending'] = s['pending'][:1] + plan
            else:
                s['pending'] = plan

            self.save_current()
            emit('accepted')
            self._launch_next()
            return

    def shutdown(self) -> None:
        self.stop_worker(who=None, clear_queue=True)
        self.codex.close()
        self.agy.close()


def main() -> None:
    eng = CollaborationEngine()

    def _read_stdin() -> None:
        for raw in sys.stdin.buffer:
            try:
                obj = json.loads(raw)
                if isinstance(obj, dict) and obj.get('op') not in ('_worker_done', '_worker_failed', '_models', '_capabilities'):
                    eng.q.put(obj)
            except Exception:
                pass
        eng.q.put({'op': 'quit'})

    threading.Thread(target=_read_stdin, daemon=True).start()
    while True:
        x = eng.q.get()
        if x.get('op') == 'quit':
            eng.shutdown()
            break
        try:
            eng.handle(x)
        except Exception as ex:
            emit('error', text=str(ex)[:280] or '请求处理出错')
            eng.render()


if __name__ == '__main__':
    main()
