"""Offline checks. Run in a separate Python process on Windows."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

temp = tempfile.TemporaryDirectory(prefix="dualai smoke ")
os.environ["DUALAI_DATA"] = temp.name
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import config_store as cfg
import collaboration as co
import permissions as pm
import versions as ver
import capabilities

class HubTests(unittest.TestCase):
    def test_default(self):
        chat = co.new_chat(cfg.load_v2_settings())
        gate = pm.PermissionGate(lambda *a, **kw: None)
        pc = chat['permissions']
        for side in (cfg.COD,cfg.AG):
            mode,rules = pm.effective_profile(pc,side)
            self.assertEqual(mode,'chat')
            self.assertEqual(set(rules.values()),{'deny'})
        self.assertEqual(gate.codex_sandbox_and_approval(pc,chat['project'])[2],str(cfg.CHAT_EMPTY_DIR))
        self.assertEqual(gate.agy_acp_mode_and_cwd(pc,chat['project'])[1],str(cfg.CHAT_EMPTY_DIR))

    def test_data(self):
        self.assertEqual(cfg.ROOT,Path(temp.name).resolve())
        with self.assertRaises(ValueError):
            cfg.root_dir('..','not-allowed')
        for p in (cfg.WORK,cfg.CHATS_DIR,cfg.ROOT,cfg.ROOT.parent):
            with self.assertRaises(ValueError):
                ver.validate_project_dir(p)
        self.assertEqual(ver.validate_project_dir(cfg.DEFAULT_PROJECT),cfg.DEFAULT_PROJECT)
        self.assertEqual(cfg.sync_agy_safe_customizations(),{'skills':[], 'rules':[]})

    def test_review(self):
        for mode,lead in [('A',cfg.COD),('B',cfg.AG)]:
            steps,_ = co.build_task_plan({'mode':mode},'测试')
            self.assertEqual([s['readonly'] for s in steps],[False,True,False])
            self.assertEqual(steps[0]['who'],lead)
            self.assertNotEqual(steps[1]['who'],lead)
            self.assertEqual(steps[2]['who'],lead)

    def test_blind(self):
        steps,_ = co.build_task_plan({'mode':'C'},'比较方案')
        self.assertTrue(steps[0]['parallel'])
        self.assertEqual(len(steps[0]['tasks']),2)
        self.assertTrue(all(t['blind'] and t['readonly'] for t in steps[0]['tasks']))
        self.assertTrue(all(t['readonly'] for t in steps[1:3]))

    def test_route(self):
        for task,mode in [('写代码','A'),('润色论文','B'),('比较方案','C'),('分别执行','PARALLEL')]:
            self.assertEqual(co.smart_route_d(task)['route'],mode)

    def test_split(self):
        steps,_ = co.build_task_plan({'mode':'E'},'',{'codex':'测试','agy':'复核'})
        self.assertEqual([t['customPrompt'] for t in steps[0]['tasks']],['测试','复核'])

    def test_restore(self):
        p=cfg.DEFAULT_PROJECT/'示例.txt'
        p.write_bytes(b'first')
        sha=ver.store_blob(p)
        p.write_bytes(b'second')
        with self.assertRaises(ValueError):
            ver.restore_file_version(str(p),sha,sha,str(cfg.DEFAULT_PROJECT))
        self.assertEqual(p.read_bytes(),b'second')
        ver.restore_file_version(str(p),sha,ver.sha256_file(p),str(cfg.DEFAULT_PROJECT))
        self.assertEqual(p.read_bytes(),b'first')
        (ver.OBJECTS_DIR/sha[:2]/sha).write_bytes(b'corrupt')
        self.assertIsNone(ver.read_blob(sha))

if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        temp.cleanup()
