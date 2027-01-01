"""Windows regression suite. No external processes, credentials or model requests."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

BASE = Path.cwd()
APP = Path(__file__).resolve().parents[1] / 'app'
sys.path.insert(0, str(APP))
tmp = tempfile.TemporaryDirectory(prefix='DualAI 验收 ')
os.environ['DUALAI_DATA'] = tmp.name
os.environ.pop('DUALAI_CLI_FALLBACK', None)

import config_store as cfg
import engine
import permissions as pm
import protocols as proto
import versions as ver
import capabilities as caps


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        for name in ('detect_codex_exe', 'detect_agy_exe'):
            self.enterContext(patch.object(cfg, name, return_value=None))
        self.enterContext(patch.object(engine, 'emit'))
        self.hub = engine.CollaborationEngine()
        self.addCleanup(self.hub.shutdown)
        self.project = str(cfg.DEFAULT_PROJECT)

    def drain(self):
        while self.hub.is_busy():
            self.hub.handle(self.hub.q.get(timeout=5))

    def test_six_calls_via_protocol_adapters(self):
        hub = self.hub
        co, ag = hub.codex, hub.agy
        calls = []
        def codex(method, params, **kw):
            if method == 'thread/start':
                return {'thread': {'id': 'co'}}
            if method != 'turn/start':
                raise AssertionError(method)
            calls.append(('co', params['input'][0]['text']))
            co._on_notification('item/agentMessage/delta', {'threadId':'co', 'delta':'CO_REPLY'})
            co._on_notification('turn/completed', {'threadId':'co', 'turn':{'status':'completed'}})
            return {'turn': {'id':'turn'}}
        def agy(method, params, **kw):
            if method == 'session/new':
                return {'sessionId':'ag', 'models':{'currentModelId':'test'}}
            if method == 'session/set_config_option':
                return {'configOptions':[{'id':'mode','currentValue':'plan'}]}
            if method != 'session/prompt':
                raise AssertionError(method)
            calls.append(('ag',params['prompt'][0]['text']))
            ag._on_notification('session/update', {'sessionId':'ag','update':{
                'sessionUpdate':'agent_message_chunk','content':{'text':'AG_REPLY'}}})
            return {'stopReason':'end_turn'}
        for client, callback in [(co,codex),(ag,agy)]:
            client.ensure_connected = Mock()
            client.rpc = Mock()
            client.rpc.call.side_effect = callback
        hub.handle({'op':'send','text':'比较计费方式','options':{'mode':'C'}})
        self.drain()
        self.assertFalse(hub.s['pending'], hub.s['messages'])
        self.assertCountEqual([c[0] for c in calls], ['co','ag'] * 3)
        for _, prompt in calls[:2]:
            self.assertNotIn('_REPLY',prompt)
        self.assertIn('AG_REPLY',calls[2][1])
        self.assertIn('CO_REPLY',calls[3][1])
        self.assertEqual(len(hub.s['messages']),7)

    def retry(self, failure_first, restart):
        hub = self.hub
        hub.codex.run_turn = Mock(return_value={'text':'completed-once'})
        hub.agy.run_turn = Mock(side_effect=RuntimeError('offline'))
        hub.handle({'op':'send','text':'test','options':{'mode':'E','parallel':True}})
        pair = [hub.q.get(timeout=3),hub.q.get(timeout=3)]
        for event in sorted(pair,key=lambda e: (e['op']=='_worker_failed') != failure_first):
            hub.handle(event)
        self.assertTrue(hub.s['paused'])
        self.assertEqual(len(hub.s['pending']),1)
        if restart:
            old_id = hub.s['id']
            hub = self.hub = engine.CollaborationEngine()
            self.addCleanup(hub.shutdown)
            hub.handle({'op':'load','id':old_id})
            self.assertTrue(hub.s['paused'])
        hub.codex.run_turn = Mock(side_effect=AssertionError('duplicate'))
        hub.agy.run_turn = Mock(return_value={'text':'retry-success'})
        hub.handle({'op':'resume'})
        self.drain()
        hub.codex.run_turn.assert_not_called()
        hub.agy.run_turn.assert_called_once()
        self.assertFalse(hub.s['pending'])

    def test_failure_first(self):
        self.retry(True, False)

    def test_failure_last_restart(self):
        self.retry(False, True)

    def test_stale_completion(self):
        hub = self.hub
        hub.handle({'op':'_worker_done','chatId':hub.s['id'],'who':cfg.COD,'token':'old','stepId':'gone'})
        self.assertFalse(hub.s['messages'])

    def test_cancel_before_completion(self):
        hub = self.hub
        hub.codex.run_turn = Mock(return_value={'text':'unwanted'})
        hub.handle({'op':'send','text':'test','options':{'mode':'E','target':'co'}})
        done = hub.q.get(timeout=3)
        hub.handle({'op':'stop'})
        hub.handle(done)
        self.assertFalse(hub.is_busy())
        self.assertFalse(hub.s['pending'])
        self.assertNotIn('unwanted', [m['text'] for m in hub.s['messages']])

    def test_mode_failure_stops_even_with_fallback(self):
        hub = self.hub
        ag = hub.agy
        ag.ensure_connected = Mock()
        ag.ensure_session = Mock(return_value=('test',{}))
        ag.rpc = Mock()
        ag.rpc.call.side_effect = TimeoutError()
        hub.fallback.run = Mock()
        with patch.dict(os.environ, {'DUALAI_CLI_FALLBACK':'1'}):
            hub.handle({'op':'send','text':'test','options':{'mode':'E','target':'ag'}})
            self.drain()
        self.assertTrue(hub.s['paused'])
        ag.rpc.call.assert_called_once()
        hub.fallback.run.assert_not_called()

    def test_mode_mismatch_rejected(self):
        ag = self.hub.agy
        ag.rpc = Mock()
        for response in (None, {}, {'configOptions':[{'id':'mode','currentValue':'auto'}]}):
            ag.rpc.call.return_value = response
            with self.assertRaises(proto.ModeError):
                ag._apply_config('id', {}, '', '', 'plan')

    def test_no_permanent_acp_grant(self):
        ag = self.hub.agy
        ag._turns['test'] = {'on_event':Mock(),'chatId':'c','permCfg':{'mode':'autonomous'},'projectDir':self.project}
        with patch.object(ag.gate, 'evaluate', return_value='allow_session'):
            result = ag._on_request(1,'session/request_permission',{'sessionId':'test',
                'options':[{'kind':'allow_always','optionId':'always'}]})
        self.assertEqual(result['result']['outcome']['outcome'],'cancelled')

    def test_refusal_and_late_reply(self):
        def respond(kind, **data):
            if kind == 'permissionRequest':
                req = data['request']['id']
                self.assertTrue(gate.resolve(req,'deny'))
                self.assertFalse(gate.resolve(req,'allow_session'))
        gate = pm.PermissionGate(respond)
        result = gate.evaluate('room',cfg.COD,{'mode':'autonomous'},'permissions',
                               title='test',project_dir=self.project,timeout_sec=0.5)
        self.assertEqual(result,'deny')
        self.assertFalse(gate.has_pending_for_chat('room'))

    def test_permissions_do_not_persist_implicitly(self):
        hub = self.hub
        hub.s['sessions']['codexThreadId'] = 'old'
        hub.handle({'op':'savePermissions','permissions':{'mode':'autonomous'}})
        self.assertFalse(hub.s['sessions']['codexThreadId'])
        hub.handle({'op':'new'})
        self.assertEqual(hub.s['permissions']['mode'],'chat')
        self.assertEqual(set(pm.effective_profile({'mode':'custom'},cfg.AG)[1].values()),{'deny'})

    def test_start_with_no_clients(self):
        with patch.object(Path, 'home', return_value=cfg.ROOT):
            result = caps.build_model_catalog(self.hub.codex,self.hub.agy,refresh=True)
        self.assertTrue(result['failed'])
        self.assertFalse(any(result['available']))
        self.assertFalse(any(result['live'].values()))

    def test_attachment_privacy(self):
        import base64
        from collaboration import process_attachments
        sample = {'name':'test.txt','data':base64.b64encode(b'hello').decode()}
        item = process_attachments(self.hub.s['id'], [sample])
        self.assertIn('hello',item['material'])
        self.assertNotIn(str(cfg.ROOT),item['material'])
        with self.assertRaises(ValueError):
            process_attachments(self.hub.s['id'], [sample] * 33)

    def test_catalog_is_not_login(self):
        client = Mock()
        client.rpc.call.side_effect = [{'account':None}, {'data':[{'id':'demo'}]}]
        with patch.object(Path, 'home', return_value=cfg.ROOT):
            catalog = caps.build_model_catalog(client, self.hub.agy, refresh=True)
        self.assertTrue(catalog['live']['codex'])
        self.assertFalse(catalog['codexAccount'])
        self.assertFalse(catalog['live']['agy'])

    def test_history_guard(self):
        p = cfg.DEFAULT_PROJECT / '子目录' / 'test.txt'
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b'original')
        tracker = ver.TurnFileTracker(self.project,'test',cfg.AG,True)
        tracker.begin()
        p.write_bytes(b'changed')
        tracker.finish()
        record = ver.list_file_versions(str(p), self.project)[0]
        self.assertEqual(record['currentSha'],ver.sha256_file(p))
        req = {'op':'restoreVersion','path':str(p),'sha':record['beforeSha']}
        with self.assertRaises(ValueError):
            self.hub.handle(req)
        req['expectedCurrentSha'] = record['currentSha']
        p.write_bytes(b'edit')
        with self.assertRaises(ValueError):
            self.hub.handle(req)
        self.assertEqual(p.read_bytes(),b'edit')
        req['expectedCurrentSha'] = ver.sha256_file(p)
        self.hub.handle(req)
        self.assertEqual(p.read_bytes(),b'original')
        self.assertEqual(ver.list_file_versions(str(p),self.project)[0]['type'],'恢复')

    def test_missing_or_recreated_target(self):
        p = cfg.DEFAULT_PROJECT / 'original.txt'
        p.write_bytes(b'restore')
        sha = ver.store_blob(p)
        target = cfg.DEFAULT_PROJECT / 'absent.txt'
        with self.assertRaises(ValueError):
            ver.restore_file_version(str(target),sha,sha,self.project)
        target.write_bytes(b'external')
        with self.assertRaises(ValueError):
            ver.restore_file_version(str(target),sha,'',self.project)
        self.assertEqual(target.read_bytes(),b'external')

    def test_large_changes_do_not_evict_user_prompt(self):
        import collaboration as collab
        chat = collab.new_chat(cfg.load_v2_settings())
        chat['batch'] = 'batch-now'
        many_changes = [{'type': '新建', 'path': str(cfg.DEFAULT_PROJECT / f'sub_{i}' / f'generated_output_file_{i}.txt')} for i in range(600)]
        chat['messages'] = [
            collab.make_msg('user', '请审查候选版并核验构建产物完整性', batch='batch-now'),
            collab.make_msg(cfg.COD, '已完成初步构建与测试', tag='第 1 轮', batch='batch-now', changes=many_changes),
        ]
        prompt, _ = collab.build_turn_prompt(chat, cfg.AG, {'tag': '第 1 轮'}, False, self.hub.gate)
        self.assertIn('请审查候选版并核验构建产物完整性', prompt)
        self.assertIn('其余 575 项文件变更已省略', prompt)
        self.assertLess(len(prompt.encode('utf-8')), 120000)

    def test_utf8_budget_keeps_user_and_current_replies(self):
        import collaboration as collab
        import json
        chat = self.hub.s
        chat['batch'] = 'now'
        instruction = '首句' + '甲' * 33000 + '最后的要求'
        chat['messages'] = [collab.make_msg('user', instruction, batch='now', material='🙂' * 24000)]
        for i in range(4):
            chat['messages'].append(collab.make_msg(cfg.COD, f'答案{i}' + '文"\\\n' * 30000, batch='now'))
        prompt, _ = collab.build_turn_prompt(chat, cfg.AG, {}, False, self.hub.gate)
        self.assertLessEqual(len(cfg.pack(prompt).encode('utf8')) - 2, collab.MAX_PROMPT_BYTES)
        entries = [json.loads(row) for row in prompt.split('【对话上下文】\n')[1].splitlines()]
        self.assertEqual(entries[0]['内容'], instruction)
        self.assertEqual(len(entries), 5)
        for i in range(4):
            self.assertIn(f'答案{i}', entries[i+1]['内容'])

    def test_large_split_avoids_duplicate_instruction(self):
        import collaboration as collab
        task = '测试' * 15000
        hub = self.hub
        hub.codex.run_turn = Mock(return_value={'text':'ok'})
        hub.handle({'op':'send','splitTasks':{'codex':task},'options':{'mode':'E'}})
        self.drain()
        prompt = hub.codex.run_turn.call_args.kwargs['prompt']
        self.assertEqual(prompt.count(task), 1)
        self.assertLessEqual(collab._wire_size(prompt), collab.MAX_PROMPT_BYTES)

    def test_reject_oversize_before_submission(self):
        hub = self.hub
        with self.assertRaisesRegex(ValueError, '拆成'):
            hub.handle({'op':'send','text':'长' * 40000})
        self.assertFalse(hub.s['messages'])
        self.assertFalse(hub.is_busy())

    def test_no_read_skips_scan_and_denies_requests(self):
        hub = self.hub
        cfg_no_read = {'mode':'custom','rules':{**pm.preset_matrix('autonomous'),'file_read':'deny'}}
        hub.handle({'op':'savePermissions','permissions':cfg_no_read})
        hub.codex.run_turn = Mock(return_value={'text':'ok'})
        hub.agy.run_turn = Mock(return_value={'text':'ok'})
        with patch.object(ver, 'TurnFileTracker') as tracker:
            hub.handle({'op':'send','text':'test','options':{'mode':'E','parallel':True},
                        'files':[{'name':'sample.txt','data':'SGk='}]})
            self.drain()
            tracker.assert_not_called()
        for who, client in [(cfg.AG, hub.agy), (cfg.COD, hub.codex)]:
            self.assertNotIn(str(cfg.ROOT),client.run_turn.call_args.kwargs['prompt'])
            self.assertEqual(hub.gate.evaluate('t',who,cfg_no_read,'file_change','edit',
                             paths=[self.project],project_dir=self.project,timeout_sec=.1),'deny')

    def test_read_approval_precedes_snapshot(self):
        hub = self.hub
        profile = {'mode':'custom','rules':{**pm.preset_matrix('autonomous'),'file_read':'ask'}}
        hub.handle({'op':'savePermissions','permissions':profile})
        with patch.object(ver, 'TurnFileTracker') as tracker, patch.object(hub.gate,'evaluate',return_value='deny') as gate, \
                patch.object(hub.codex,'run_turn') as run:
            hub.handle({'op':'send','text':'test','options':{'mode':'E','target':'co'}})
            self.drain()
            gate.assert_called_once()
            tracker.assert_not_called()
            run.assert_not_called()
        self.assertTrue(hub.s['paused'])

    def test_parallel_native_session_sees_peer_reply(self):
        hub = self.hub
        hub.codex.loaded_threads.add('co-1')
        hub.agy.loaded_sessions['ag-1'] = {'cwd': str(cfg.CHAT_EMPTY_DIR), 'models': {'currentModelId': 'm'}}
        hub.s['sessions'] = {'codexThreadId': 'co-1', 'agySessionId': 'ag-1'}
        hub.codex.run_turn = Mock(return_value={'threadId': 'co-1', 'text': 'CODEX_PARALLEL_OUT'})
        hub.agy.run_turn = Mock(return_value={'sessionId': 'ag-1', 'text': 'AGY_PARALLEL_EARLY'})
        hub.handle({'op': 'send', 'text': '第一轮并行任务', 'options': {'mode': 'E', 'target': 'all', 'parallel': True}})
        pair = [hub.q.get(timeout=3), hub.q.get(timeout=3)]
        # Deliver Antigravity completion BEFORE Codex completion
        for ev in sorted(pair, key=lambda e: 0 if e['who'] == cfg.AG else 1):
            hub.handle(ev)
        captured = []
        hub.codex.run_turn = Mock(side_effect=lambda **kw: (captured.append(kw['prompt']), {'threadId': 'co-1', 'text': 'CODEX_FOLLOWUP'})[1])
        hub.handle({'op': 'send', 'text': '请结合反重力刚才的结论继续', 'options': {'mode': 'E', 'target': 'co'}})
        self.drain()
        self.assertEqual(len(captured), 1)
        self.assertIn('AGY_PARALLEL_EARLY', captured[0])
        self.assertIn('请结合反重力刚才的结论继续', captured[0])

    def test_project_rw_and_custom_deny_enforced_in_sandbox_config(self):
        gate = self.hub.gate
        rw_cfg = {'unified': True, 'mode': 'project_rw', 'rules': pm.preset_matrix('project_rw')}
        sb, approval, cwd = gate.codex_sandbox_and_approval(rw_cfg, self.project, readonly_turn=False)
        self.assertEqual(sb['type'], 'workspaceWrite')
        self.assertEqual(approval, 'untrusted')
        self.assertEqual(cwd, self.project)
        self.assertEqual(gate.evaluate('c1', cfg.COD, rw_cfg, 'command', 'run', command='dir', project_dir=self.project), 'deny')
        self.assertEqual(gate.evaluate('c1', cfg.COD, rw_cfg, 'file_change', 'edit', paths=[self.project], project_dir=self.project), 'allow_once')

        custom_no_read = {'unified': True, 'mode': 'custom', 'rules': {**pm.preset_matrix('autonomous'), 'file_read': 'deny'}}
        self.assertEqual(gate.codex_sandbox_and_approval(custom_no_read, self.project)[2], str(cfg.CHAT_EMPTY_DIR))
        self.assertEqual(gate.agy_acp_mode_and_cwd(custom_no_read, self.project), ('plan', str(cfg.CHAT_EMPTY_DIR)))

if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        os.chdir(BASE)
        tmp.cleanup()
