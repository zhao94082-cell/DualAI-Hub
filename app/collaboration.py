# -*- coding: utf-8 -*-
"""Collaboration scheduler (modes A-E, dynamic routing D, parallel & split tasks,
per-worker stop/steer, persistent native sessions, long-task recovery & context compaction)."""
from __future__ import annotations
import base64, html, io, json, os, re, threading, time, xml.etree.ElementTree as ET, zipfile
from pathlib import Path
from typing import Any, Callable
import config_store as cfg
import permissions as perm
import protocols as proto
import versions as ver


def default_options(v2_settings: dict) -> dict:
    return {
        'mode': 'E',
        'target': 'all',
        'rounds': 1,
        'parallel': False,
        'codex': v2_settings.get('codexModel', ''),
        'codexEffort': v2_settings.get('codexEffort', 'high'),
        'agy': v2_settings.get('agyModel', ''),
        'agyThought': v2_settings.get('agyThought', 'high'),
        'timeoutSeconds': int(v2_settings.get('timeoutSeconds', 0)),
        'writable': False,  # legacy mirror for backward UI compatibility
    }


def make_msg(who: str, text: str, **kw) -> dict:
    return {'who': who, 'text': text, 'time': cfg.now_iso(), **kw}


def new_chat(v2_settings: dict) -> dict:
    p_cfg = perm.normalize_permission_config(v2_settings.get('permissions'))
    return {
        'id': cfg.uid(14),
        'title': '新对话',
        'messages': [],
        'updated': cfg.now_iso(),
        'project': str(cfg.DEFAULT_PROJECT),
        'options': default_options(v2_settings),
        'permissions': p_cfg,
        'sessions': {'codexThreadId': '', 'agySessionId': ''},
        'sharedMemory': v2_settings.get('sharedMemory', ''),
        'summary': '',
        'completedTasks': [],
        'pending': [],
        'batch': '',
        'paused': False,
        'schemaVersion': 2,
    }


def upgrade_chat_in_memory(s: dict, v2_settings: dict) -> dict:
    """Non-destructively normalize 1.x chat dicts into 2.0 shape in memory."""
    opts = default_options(v2_settings)
    if isinstance(s.get('options'), dict):
        opts.update(s['options'])
    s['options'] = opts
    if not isinstance(s.get('permissions'), dict):
        # Preserve legacy writable=False as 'chat', otherwise default to 'autonomous'
        base_p = perm.normalize_permission_config(v2_settings.get('permissions'))
        if opts.get('writable') is False:
            base_p['unified'] = True
            base_p['mode'] = 'chat'
            base_p['rules'] = perm.preset_matrix('chat')
        s['permissions'] = base_p
    else:
        s['permissions'] = perm.normalize_permission_config(s['permissions'])
    s.setdefault('project', str(cfg.DEFAULT_PROJECT))
    s.setdefault('sessions', {'codexThreadId': '', 'agySessionId': ''})
    s.setdefault('sharedMemory', v2_settings.get('sharedMemory', ''))
    s.setdefault('summary', '')
    s.setdefault('completedTasks', [])
    s.setdefault('pending', [])
    s.setdefault('batch', '')
    s.setdefault('paused', False)
    return s


def load_all_history(v2_settings: dict) -> dict[str, dict]:
    all_chats: dict[str, dict] = {}
    for f in cfg.CHATS_DIR.glob('*/chat.json'):
        try:
            if f.resolve() != f:
                continue
            s = json.loads(f.read_text('utf-8-sig'))
            cid = str(s.get('id', '')).strip()
            if not re.fullmatch(r'[A-Za-z0-9_-]{6,64}', cid) or f.parent.name != cid:
                continue
            s.setdefault('title', '未命名对话')
            s.setdefault('updated', cfg.now_iso())
            s.setdefault('messages', [])
            s = upgrade_chat_in_memory(s, v2_settings)
            if s.get('pending'):
                s['paused'] = True
            all_chats[s['id']] = s
        except Exception:
            continue
    if cfg.RUNS_DIR.is_dir():
        for f in cfg.RUNS_DIR.glob('*/status.json'):
            try:
                if f.resolve() != f:
                    continue
                old = json.loads(f.read_text('utf-8-sig'))
                d = f.parent
                def rd(name):
                    p = d / name
                    if p.resolve().parent != d:
                        raise ValueError()
                    return p.read_text('utf-8-sig').strip()
                t = rd('task.md')
                s = new_chat(v2_settings)
                s.update(id='run-' + d.name, title=t[:32], updated=old.get('end') or old['start'], legacy=True)
                s['options']['mode'] = old.get('mode', 'E')
                s['messages'] = [make_msg('user', t)]
                s['messages'][0]['time'] = old.get('start', cfg.now_iso())
                for z in old.get('steps', []):
                    if not z.get('file'):
                        continue
                    m = make_msg(z['who'], rd(z['file']), tag='第 ' + str(z.get('round', 1)) + ' 轮')
                    m['time'] = z.get('finished') or old.get('start', cfg.now_iso())
                    s['messages'].append(m)
                all_chats[s['id']] = s
            except Exception:
                continue
    return all_chats


def render_transcript(s: dict) -> str:
    rows = ['# ' + s['title']]
    if s.get('sharedMemory'):
        rows.append('> 共享研究背景与偏好：' + s['sharedMemory'])
    for m in s['messages']:
        label = {'user': '我', 'note': '系统'}.get(m['who'], m['who'])
        rows.append('## ' + label + '  ·  ' + m.get('time', '')[:19].replace('T', ' ') + '  ' + m.get('tag', ''))
        if m.get('files'):
            rows.append('附件：' + '、'.join(m['files']))
        rows.append(m['text'])
        for ch in m.get('changes', []):
            rows.append(f"- [{ch.get('type', '修改')}] {ch.get('path', '')}")
    return '\n\n'.join(rows) + '\n'


def export_docx_simple(path: Path, text: str) -> None:
    def x(s):
        return html.escape(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', s))
    paras = []
    for l in text.splitlines():
        color, size = ('143631', '36') if l.startswith('# ') else ('137765', '24') if l.startswith('## ') else ('29373D', '22')
        t = re.sub(r'^##? ', '', l)
        paras.append(
            f'<w:p><w:pPr><w:spacing w:after="100" w:line="340"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Calibri" w:eastAsia="Microsoft YaHei"/><w:color w:val="{color}"/><w:sz w:val="{size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{x(t)}</w:t></w:r></w:p>'
        )
    with zipfile.ZipFile(path, 'x', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + ''.join(paras) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>')


def _office_archive(data: bytes):
    archive = zipfile.ZipFile(io.BytesIO(data))
    entries = archive.infolist()
    if len(entries) > 4000 or sum(e.file_size for e in entries) > 64 * 1024 * 1024:
        archive.close()
        raise ValueError('文件解压后过大，跳过预览')
    return archive


def process_attachments(chat_id: str, raw_files: list[dict], include_paths: bool = False) -> dict:
    """Save attachments to DATA_ROOT\\chats\\<id>\\files\\ without rigid 1.x format caps,
    extracting text previews where helpful AND preserving native image/binary paths for both AIs."""
    files_dir = cfg.root_dir('chats', chat_id, 'files')
    names: list[str] = []
    images: list[str] = []
    saved_paths: list[str] = []
    extracts: list[str] = []

    if len(raw_files) > 32 or sum(len(item['data']) for item in raw_files) > 64 * 1024 * 1024 + 128:
        raise ValueError('单次最多添加 32 个文件，合计不超过 48 MiB。')
    remaining = 48 * 1024 * 1024
    for item in raw_files:
        orig_name = Path(str(item.get('name', 'file'))).name[:160]
        ext = Path(orig_name).suffix.lower()
        data = base64.b64decode(item['data'], validate=True)
        remaining -= len(data)
        if remaining < 0:
            raise ValueError('附件合计超过 48 MiB。')
        if not data:
            continue
        safe_base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', orig_name)
        dest = files_dir / f'{cfg.uid(6)}-{safe_base}'
        dest.write_bytes(data)
        names.append(orig_name)
        saved_paths.append(str(dest))

        if ext in ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'):
            images.append(dest.name)
            continue

        # Extract text preview for common document/data formats; binary/large files remain readable on disk by AI tools!
        snippet = ''
        try:
            if ext == '.pdf':
                import pymupdf
                with pymupdf.open(stream=data, filetype='pdf') as pdf:
                    if not pdf.needs_pass:
                        snippet = '\n'.join(p.get_text() for p in pdf[:40])
            elif ext == '.docx':
                with _office_archive(data) as z:
                    raw = z.read('word/document.xml')
                    if b'<!DOCTYPE' not in raw.upper():
                        root = ET.fromstring(raw)
                        snippet = '\n'.join(''.join(t.text or '' for t in p.findall('.//{*}t')) for p in root.iterfind('.//{*}p'))
            elif ext == '.xlsx':
                with _office_archive(data) as z:
                    def _xml(n):
                        r = z.read(n)
                        return ET.fromstring(r) if b'<!DOCTYPE' not in r.upper() else ET.Element('x')
                    def _txt(el):
                        return ''.join(t.text or '' for t in el.findall('.//{*}t'))
                    ss = [_txt(si) for si in _xml('xl/sharedStrings.xml')] if 'xl/sharedStrings.xml' in z.namelist() else []
                    rows = []
                    for sf in sorted(n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', n))[:8]:
                        rows.append(f'[{sf}]')
                        for row in _xml(sf).findall('.//{*}row')[:120]:
                            vals = []
                            for c in row.findall('{*}c'):
                                v = c.findtext('{*}v') or _txt(c)
                                if c.get('t') == 's' and v.isdigit() and int(v) < len(ss):
                                    v = ss[int(v)]
                                vals.append(f"{c.get('r', '')}={v}")
                            rows.append('\t'.join(vals))
                    snippet = '\n'.join(rows)
            elif ext == '.pptx':
                with _office_archive(data) as z:
                    slides = []
                    for sf in sorted(n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml', n)):
                        xml = z.read(sf)
                        if b'<!DOCTYPE' in xml.upper():
                            continue
                        root = ET.fromstring(xml)
                        texts = [t.text for t in root.findall('.//{*}t') if t.text]
                        slides.append(f'[{Path(sf).stem}] ' + ' '.join(texts))
                    snippet = '\n'.join(slides)
            elif ext in ver.TEXT_EXTS or len(data) < 256 * 1024:
                if b'\x00' not in data[:4096]:
                    snippet = ver.decode_text_bytes(data)
        except Exception:
            snippet = ''

        label = f'{orig_name} | 路径：{dest}' if include_paths else orig_name
        if snippet.strip():
            trimmed = snippet.strip()
            if len(trimmed) > 18000:
                trimmed = trimmed[:18000] + '\n...（预览已截断）'
            extracts.append(f'【附件：{label}】\n{trimmed}')
        else:
            extracts.append(f'【附件：{label} | 大小：{len(data)} 字节，未提取到文本，请勿假设已读到内容】')

    return {'names': names, 'images': images, 'paths': saved_paths, 'material': '\n\n'.join(extracts)}


def smart_route_d(text: str) -> dict:
    """Task-understanding dynamic router for Mode D.
    Analyzes task structure to pick A (Codex lead), B (Antigravity lead),
    C (independent peer discussion), or PARALLEL (complementary split subtasks)."""
    t = text.strip()
    has_code = bool(re.search(r'代码|编程|程序|脚本|调试|重构|bug|python|sql|javascript|算法|统计|数据清洗|自动化|脚本运行|回归|绘图|编译', t, re.I))
    has_writing = bool(re.search(r'论文|综述|文献|写作|摘要|润色|去\s*AI|改写|报告|PPT|演示文稿|Word|docx|文案|学术|审稿', t, re.I))
    has_debate = bool(re.search(r'争议|辩论|比较|取舍|选题|框架|分歧|利弊|决策|背靠背|对比|方案选择|值不值得', t))
    has_multi = bool(re.search(r'同时|并行|分别|分工|一边.*一边|两件事|子任务|拆成|既要.*又要', t))

    if has_multi or (has_code and has_writing and len(t) > 35):
        return {
            'route': 'PARALLEL',
            'reason': '任务同时包含工程/分析与文档/综述或明确并行需求，拆分为互补子任务并行执行后交叉复核',
            'codexTask': f'请专注完成以下任务中的工程、代码/数据处理、技术验证与结构实现部分，并产出可验证文件或结果：\n{t}',
            'agyTask': f'请专注完成以下任务中的研究分析、文档写作、方案审查与质量把关部分（注意避免直接覆盖 Codex 正在写入的同名文件）：\n{t}',
        }
    if has_debate:
        return {'route': 'C', 'reason': '任务涉及方案比较、权衡或开放性决策，采用 C 模式背靠背独立提案后交叉质疑'}
    if has_code and not has_writing:
        return {'route': 'A', 'reason': '任务以代码开发、数据分析或程序调试为核心，采用 A 模式由 Codex 主导执行、Antigravity 独立审查'}
    if has_writing and not has_code:
        return {'route': 'B', 'reason': '任务以学术写作、综述整理、润色或文档制作为核心，采用 B 模式由 Antigravity 主导、Codex 独立核查'}
    # Lengthy complex task defaults to C for balanced dual perspective
    return {'route': 'C', 'reason': '综合性任务，采用 C 模式双视角独立分析并交叉验证'}


def build_task_plan(opts: dict, text: str, split_tasks: dict | None = None, max_turns: int = 12) -> tuple[list[dict], str]:
    """Build executable step queue. Each item is either a serial step or a parallel group.
    Returns (steps, route_label)."""
    mode = opts['mode']
    if split_tasks and (split_tasks.get('codex') or split_tasks.get('agy')):
        sub_items = []
        if split_tasks.get('codex'):
            sub_items.append({'id': cfg.uid(10), 'who': cfg.COD, 'tag': '专项任务', 'customPrompt': split_tasks['codex'], 'readonly': False})
        if split_tasks.get('agy'):
            sub_items.append({'id': cfg.uid(10), 'who': cfg.AG, 'tag': '专项任务', 'customPrompt': split_tasks['agy'], 'readonly': False})
        if len(sub_items) == 2:
            return [{'id': cfg.uid(10), 'parallel': True, 'tag': '并行分工', 'tasks': sub_items}], '并行派发'
        return sub_items, '定向派发'

    route_note = mode
    if mode == 'D':
        r = smart_route_d(text)
        route_note = f"D → {r['route']}（{r['reason']}）"
        if r['route'] == 'PARALLEL':
            return [
                {
                    'id': cfg.uid(10), 'parallel': True, 'tag': '智能并行分工',
                    'tasks': [
                        {'id': cfg.uid(10), 'who': cfg.COD, 'tag': '并行子任务 · 工程/执行', 'customPrompt': r['codexTask'], 'readonly': False},
                        {'id': cfg.uid(10), 'who': cfg.AG, 'tag': '并行子任务 · 分析/文档', 'customPrompt': r['agyTask'], 'readonly': False},
                    ],
                },
                {'id': cfg.uid(10), 'who': cfg.COD, 'tag': '交叉整合与复核', 'readonly': False},
                {'id': cfg.uid(10), 'who': cfg.AG, 'tag': '最终质量审查', 'readonly': True},
            ], route_note
        mode = r['route']

    if mode in ('A', 'B'):
        lead, rev = (cfg.COD, cfg.AG) if mode == 'A' else (cfg.AG, cfg.COD)
        return [
            {'id': cfg.uid(10), 'who': lead, 'tag': '规划与执行', 'readonly': False},
            {'id': cfg.uid(10), 'who': rev, 'tag': '独立审查', 'readonly': True},
            {'id': cfg.uid(10), 'who': lead, 'tag': '修订定稿', 'readonly': False},
        ], route_note

    if mode == 'C':
        # Back-to-back independent proposals can run in parallel!
        return [
            {
                'id': cfg.uid(10), 'parallel': True, 'tag': '背靠背独立提案',
                'tasks': [
                    {'id': cfg.uid(10), 'who': cfg.COD, 'tag': '独立提案', 'readonly': True, 'blind': True},
                    {'id': cfg.uid(10), 'who': cfg.AG, 'tag': '独立提案', 'readonly': True, 'blind': True},
                ],
            },
            {'id': cfg.uid(10), 'who': cfg.COD, 'tag': '交叉质疑', 'readonly': True},
            {'id': cfg.uid(10), 'who': cfg.AG, 'tag': '交叉质疑', 'readonly': True},
            {'id': cfg.uid(10), 'who': cfg.COD, 'tag': '最终意见', 'readonly': False},
            {'id': cfg.uid(10), 'who': cfg.AG, 'tag': '最终意见', 'readonly': False},
        ], route_note

    # Mode E: free group chat
    target = opts.get('target', 'all')
    rounds = max(1, min(int(opts.get('rounds', 1)), max_turns // 2))
    if target == 'all' and opts.get('parallel'):
        steps = []
        for i in range(rounds):
            steps.append({
                'id': cfg.uid(10), 'parallel': True, 'tag': f'第 {i+1} 轮 · 并行',
                'tasks': [
                    {'id': cfg.uid(10), 'who': cfg.COD, 'tag': f'第 {i+1} 轮', 'readonly': False},
                    {'id': cfg.uid(10), 'who': cfg.AG, 'tag': f'第 {i+1} 轮', 'readonly': False},
                ],
            })
        return steps, '@双方（并行）'

    speakers = {'all': [cfg.COD, cfg.AG], 'co': [cfg.COD], 'ag': [cfg.AG]}.get(target, [cfg.COD, cfg.AG])
    eff_rounds = rounds if len(speakers) == 2 else 1
    steps = []
    for i in range(eff_rounds):
        for w in speakers:
            steps.append({'id': cfg.uid(10), 'who': w, 'tag': f'第 {i+1} 轮', 'readonly': False})
    label = {'co': '@Codex', 'ag': '@反重力', 'all': '@双方'}[target]
    return steps, label


# Account for UTF-8 and JSON escaping, including the outer RPC string.
MAX_PROMPT_BYTES = 168000
MAX_INSTRUCTION_BYTES = 112000


def _wire_size(text: str) -> int:
    return len(cfg.pack(text).encode('utf8')) - 2


def validate_instruction(text: str, split_tasks: dict | None = None) -> None:
    if _wire_size(cfg.pack(text)) > MAX_INSTRUCTION_BYTES or any(
        _wire_size(cfg.pack(str(part))) > MAX_INSTRUCTION_BYTES for part in (split_tasks or {}).values()
    ):
        raise ValueError('任务文字过长，请拆成多条消息发送。原始指令没有被截断或提交。')


def _fit_field(entry: dict, key: str, value: str, limit: int) -> None:
    # Keep JSON valid even for strings containing quotes, newlines and emoji.
    def fits(candidate: str) -> bool:
        return _wire_size(cfg.pack({**entry, key: candidate})) <= limit

    if fits(value):
        entry[key] = value
        return
    marker = '…（已截断）'
    if not fits(marker):
        return
    low, high = 0, len(value)
    while low < high:
        mid = (low + high + 1) // 2
        if fits(value[:mid] + marker):
            low = mid
        else:
            high = mid - 1
    entry[key] = value[:low] + marker


def _message_line(item: dict, limit: int, required: bool, isolated: bool) -> str:
    entry = {'发言人': '用户' if item['who'] == 'user' else item['who'],
             '标签': str(item.get('tag') or '')[:120]}
    text = str(item.get('text') or '')
    if required:
        entry['内容'] = text
        if _wire_size(cfg.pack(entry)) > limit:
            raise ValueError('当前指令与任务配置合计过长，请拆分任务。')
    else:
        _fit_field(entry, '内容', text[:MAX_PROMPT_BYTES], limit)
    if '内容' not in entry:
        return ''
    if item.get('pictures'):
        _fit_field(entry, '附带图片', f"共 {len(item['pictures'])} 张", limit)
    changes = item.get('changes') or []
    if changes:
        visible = [{'类型': c.get('type'), '路径': '已隐藏' if isolated else str(c.get('path') or '')[:512]}
                   for c in changes[:25]]
        while True:
            omitted = len(changes) - len(visible)
            tail = [{'类型': '省略', '路径': f'其余 {omitted} 项文件变更已省略'}] if omitted else []
            candidate = {**entry, '已核验文件变更': visible + tail}
            if _wire_size(cfg.pack(candidate)) <= limit:
                entry = candidate
                break
            if not visible:
                break
            visible.pop()
    if item.get('material'):
        material = str(item['material'])
        if len(material) > 24000:
            material = material[:24000] + '…（附件预览已截断）'
        _fit_field(entry, '附件与路径', material, limit)
    return cfg.pack(entry)


def build_turn_prompt(
    chat: dict,
    who: str,
    step: dict,
    has_native_session: bool,
    gate: perm.PermissionGate,
) -> tuple[str, list[Path]]:
    """Build context-aware prompt for a turn.
    If the AI already has an active persistent native thread/session, send only incremental context
    (user latest request + peer replies + policy boundary) to preserve native memory without bloat;
    otherwise inject sharedMemory + compacted summary + recent transcript."""
    tag = step.get('tag', '')
    blind = bool(step.get('blind'))
    custom_prompt = step.get('customPrompt') or ''
    project_dir = chat.get('project') or str(cfg.DEFAULT_PROJECT)
    policy_line = gate.build_policy_instruction(who, chat['permissions'], project_dir)

    role_rules = {
        '规划与执行': '你是主导方，请在授权范围内直接完成任务、编写/运行代码、生成或修改文件，并说明核验结果。',
        '独立审查': '你是独立审查方，请核查主导方的结论、代码、运行结果与产出文件，指出真实缺陷、风险或改进点，本轮只审查不改文件。',
        '修订定稿': '你是主导方，请吸收合理的审查意见，必要时直接修正项目文件并验证，给出定稿结论。',
        '独立提案': '请背靠背独立分析并给出你的完整提案，不猜测对方意见。',
        '交叉质疑': '请对比双方提案，独立核查证据与反例，客观指出分歧与自身不足。',
        '最终意见': '请总结共识、保留实质分歧并给出最终建议，不要替对方表态。',
        '专项任务': '请专注执行分配给你的专项子任务，产出可验证成果。',
        '交叉整合与复核': '请核查双方刚才并行产出的成果文件，做必要的整合与一致性验证。',
        '最终质量审查': '请对最终成果做独立质量复核，验证文件可读性、准确性与完整性。',
    }
    other = cfg.AG if who == cfg.COD else cfg.COD
    header = [
        f'你是「双 AI 协作中心 2.0」中的 {who}，正在与用户和 {other} 协作。请使用简体中文回答，只输出你的回复，不要伪造工具结果或代他人发言。',
        policy_line,
        role_rules.get(tag, '请直接回应用户的最新要求，结合对方已有发言补充、执行或审查；若任务需要文件或代码操作，请直接用你的原生工具完成并核验。'),
    ]
    if step.get('readonly'):
        header.append('本轮只读，禁止写入、执行命令和申请扩大权限。')
    if chat.get('sharedMemory'):
        header.append(f"【共享研究背景与用户偏好】\n{chat['sharedMemory']}")
    if chat.get('summary') and not has_native_session:
        header.append(f"【历史对话压缩摘要】\n{chat['summary']}")

    msgs = chat.get('messages') or []
    images: list[Path] = []
    files_dir = cfg.CHATS_DIR / chat['id'] / 'files'

    # Collect images from the latest batch (both Codex AND Antigravity receive native images in 2.0!)
    for m in reversed(msgs):
        if m.get('batch') == chat.get('batch') and m.get('pictures'):
            for pic in m['pictures']:
                p = files_dir / pic
                if p.is_file() and p.resolve().parent == files_dir.resolve() and not ver._is_reparse(p):
                    images.append(p)
            break

    # Determine which messages to include
    if has_native_session:
        # Incremental mode: include everything since this AI's last message, plus any parallel peer reply
        # that completed while this AI's previous turn was already running (tracked via seenCount).
        last_my_idx = -1
        for idx in range(len(msgs) - 1, -1, -1):
            if msgs[idx].get('who') == who:
                last_my_idx = idx
                break
        if last_my_idx >= 0:
            seen_at = msgs[last_my_idx].get('seenCount')
            start_idx = min(last_my_idx + 1, int(seen_at)) if isinstance(seen_at, int) and seen_at >= 0 else (last_my_idx + 1)
            slice_msgs = [m for idx, m in enumerate(msgs[start_idx:], start=start_idx) if idx != last_my_idx]
        else:
            slice_msgs = msgs
        if not [m for m in slice_msgs if m.get('who') != 'note']:
            slice_msgs = [m for m in msgs if m.get('who') != 'note'][-4:]
    else:
        slice_msgs = msgs

    current = chat.get('batch')
    request = next((m for m in reversed(msgs) if m.get('who') == 'user' and m.get('batch') == current), None)
    if request is not None and not any(m is request for m in slice_msgs):
        # Native turns should retain the original task, including a late user interruption.
        slice_msgs = [request] + slice_msgs
    prefix = '\n'.join(header) + '\n\n【对话上下文】\n'
    suffix = ''
    if custom_prompt:
        if request and request.get('text') and custom_prompt.endswith('\n' + request['text']):
            custom_prompt = custom_prompt[:-len(request['text'])] + '见本轮用户请求。'
        elif request and tag == '专项任务' and custom_prompt in request.get('text', ''):
            custom_prompt = f'仅执行本轮用户指令中分配给 {who} 的部分。'
        suffix = f'\n\n【分配给你的专属任务指令】\n{custom_prompt}'
    budget = MAX_PROMPT_BYTES - _wire_size(prefix + suffix)
    isolated = perm.effective_profile(chat['permissions'], who)[0] == 'chat'
    selected = [(i, m) for i, m in enumerate(slice_msgs)
                if m.get('who') != 'note' and not (blind and m.get('batch') == current and m.get('who') == other)]
    # Reserve the full instruction first, share remaining space between this
    # round's replies, then admit older history. Restore chronological order.
    active = [(i, m) for i, m in selected if m.get('batch') == current and m is not request]
    history = [(i, m) for i, m in selected if m.get('batch') != current]
    lines = {}
    if request is not None:
        idx = next(i for i, item in selected if item is request)
        # Keep space for peer replies even when the request contains many attachments.
        required = _wire_size(cfg.pack(request['text'])) + 2048
        reserve = min(len(active) * 4096, max(0, budget - required))
        limit = budget - reserve
        lines[idx] = _message_line(request, limit, True, isolated)
        budget -= _wire_size(lines[idx]) + 2
    for remaining, (idx, item) in zip(range(len(active), 0, -1), reversed(active)):
        line = _message_line(item, budget // remaining - 2, False, isolated)
        if line:
            lines[idx] = line
            budget -= _wire_size(line) + 2
    for idx, item in reversed(history):
        if budget < 512:
            break
        line = _message_line(item, min(budget - 2, 32000), False, isolated)
        if line:
            lines[idx] = line
            budget -= _wire_size(line) + 2
    body = prefix + '\n'.join(lines[i] for i in sorted(lines)) + suffix
    if _wire_size(body) > MAX_PROMPT_BYTES:
        raise ValueError('任务上下文过长，请缩短共享记忆或分拆任务。')
    return body, images


def compact_local_history(chat: dict) -> str:
    """Create a structured local context summary preserving user requirements & file deliverables."""
    msgs = [m for m in chat.get('messages', []) if m.get('who') != 'note']
    if len(msgs) <= 6:
        return chat.get('summary', '')
    older = msgs[:-6]
    user_reqs = [m['text'][:240].replace('\n', ' ') for m in older if m['who'] == 'user'][-8:]
    deliverables = []
    for m in older:
        for c in m.get('changes', []):
            deliverables.append(f"{m['who']} {c.get('type')} {c.get('path')}")
    parts = []
    if chat.get('summary'):
        parts.append(chat['summary'][:1200])
    if user_reqs:
        parts.append('早期用户核心要求：\n' + '\n'.join(f'- {u}' for u in user_reqs))
    if deliverables:
        parts.append('已产出文件记录：\n' + '\n'.join(f'- {d}' for d in deliverables[-15:]))
    summary = '\n\n'.join(parts)
    chat['summary'] = summary[:4000]
    return chat['summary']


def _safe_unlink_file(p: Path, expected_parent: Path) -> bool:
    """Safely delete a regular non-symlink file strictly inside expected_parent."""
    if not p.exists() and not p.is_symlink():
        return False
    if ver._is_reparse(p):
        raise ValueError(f'检测到符号链接，已拒绝删除：{p.name}')
    rp = p.resolve()
    if rp.parent != expected_parent.resolve():
        raise ValueError(f'文件路径越界，已拒绝删除：{p.name}')
    if not rp.is_file():
        raise ValueError(f'目标不是普通文件，已拒绝删除：{p.name}')
    rp.unlink()
    return True


def _safe_remove_dir_contents(target_dir: Path, root_guard: Path) -> list[str]:
    """Safely remove all regular files and subdirectories strictly inside target_dir (never follows symlinks)."""
    removed: list[str] = []
    rd = target_dir.resolve()
    rg = root_guard.resolve()
    if ver._is_reparse(target_dir) or not rd.is_relative_to(rg) or rd == rg:
        raise ValueError(f'目录路径校验未通过，已拒绝清理：{target_dir}')
    # Bottom-up walk without following links
    for dirpath, dirnames, filenames in os.walk(rd, topdown=False, followlinks=False):
        dp = Path(dirpath)
        if ver._is_reparse(dp):
            continue
        for fn in filenames:
            fp = dp / fn
            if ver._is_reparse(fp):
                raise ValueError(f'检测到符号链接，已拒绝删除：{fp.name}')
            if fp.resolve().is_relative_to(rd) and fp.is_file():
                fp.unlink()
                removed.append(fp.relative_to(rd).as_posix())
        for dn in dirnames:
            sub = dp / dn
            if not ver._is_reparse(sub) and sub.is_dir() and sub.resolve().is_relative_to(rd):
                if not any(sub.iterdir()):
                    sub.rmdir()
    return removed


def delete_agy_isolated_session_files(session_id: str) -> list[str]:
    """Delete local isolated Antigravity ACP session artifacts for a specific UUID session_id.
    Strictly scoped to DATA_ROOT\\work\\desktop\\antigravity\\.gemini\\antigravity-cli."""
    sid = str(session_id or '').strip()
    if not re.fullmatch(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}', sid):
        return []
    cli_root = (cfg.AGY_HOME / '.gemini' / 'antigravity-cli').resolve()
    if not cli_root.is_dir() or not cli_root.is_relative_to(cfg.ROOT.resolve()):
        return []
    removed: list[str] = []
    # 1. conversations/<sid>.db, .db-shm, .db-wal
    conv_dir = cli_root / 'conversations'
    if conv_dir.is_dir() and not ver._is_reparse(conv_dir):
        for suffix in ('.db', '.db-shm', '.db-wal'):
            fp = conv_dir / f'{sid}{suffix}'
            if fp.exists() and not ver._is_reparse(fp) and fp.is_file():
                try:
                    fp.unlink()
                    removed.append(f'conversations/{fp.name}')
                except Exception:
                    pass
    # 2. presence/<sid>.lock
    pres_dir = cli_root / 'presence'
    if pres_dir.is_dir() and not ver._is_reparse(pres_dir):
        fp = pres_dir / f'{sid}.lock'
        if fp.exists() and not ver._is_reparse(fp) and fp.is_file():
            try:
                fp.unlink()
                removed.append(f'presence/{fp.name}')
            except Exception:
                pass
    # 3. brain/<sid>/
    brain_dir = cli_root / 'brain' / sid
    if brain_dir.is_dir() and not ver._is_reparse(brain_dir):
        try:
            _safe_remove_dir_contents(brain_dir, cli_root / 'brain')
            if not any(brain_dir.iterdir()):
                brain_dir.rmdir()
                removed.append(f'brain/{sid}')
        except Exception:
            pass
    return removed


def delete_chat_storage(chat_id: str, agy_session_id: str = '', clean_agy_session: bool = False) -> dict:
    """Permanently delete all local chat-associated files for a validated chat_id
    (chat.json, 对话.md, uploaded attachment copies in chats/<id>/files, legacy run logs,
    and isolated local Antigravity session cache), while preserving all project outputs
    (ppt/docx/xlsx/txt/pdf etc.), exports, and file version backups."""
    cid = str(chat_id or '').strip()
    if not cid or '/' in cid or '\\' in cid or '..' in cid:
        raise ValueError('无效的会话 ID')

    deleted_files: list[str] = []
    preserved: list[str] = []
    dir_removed = False

    if cid.startswith('run-'):
        run_name = cid[4:]
        if not re.fullmatch(r'[A-Za-z0-9_.-]{4,96}', run_name) or '..' in run_name:
            raise ValueError('无效的历史任务 ID')
        runs_root = cfg.RUNS_DIR.resolve()
        target_dir = cfg.RUNS_DIR / run_name
        if ver._is_reparse(target_dir):
            raise ValueError('历史任务目录为符号链接，已拒绝删除')
        if not target_dir.is_dir():
            return {'id': cid, 'deletedFiles': [], 'preservedFiles': [], 'dirRemoved': False}
        resolved_dir = target_dir.resolve()
        if resolved_dir.parent != runs_root or resolved_dir == runs_root:
            raise ValueError('历史任务路径校验未通过，已拒绝删除')

        # Delete all legacy run conversation records (status.json, task.md, step transcripts, result.md)
        # while preserving any unexpected deliverable files (e.g. .docx/.pptx/.xlsx/.pdf/.txt).
        candidates = {'status.json', 'task.md', 'result.md'}
        status_file = resolved_dir / 'status.json'
        if status_file.is_file() and not ver._is_reparse(status_file):
            try:
                old = json.loads(status_file.read_text('utf-8-sig'))
                for z in (old.get('steps') or []):
                    fn = str(z.get('file') or '').strip()
                    if fn and '/' not in fn and '\\' not in fn and '..' not in fn:
                        candidates.add(fn)
            except Exception:
                pass
        for name in sorted(candidates):
            fp = resolved_dir / name
            if fp.exists() or fp.is_symlink():
                if _safe_unlink_file(fp, resolved_dir):
                    deleted_files.append(name)

        remaining = [p.name for p in resolved_dir.iterdir()]
        if not remaining:
            resolved_dir.rmdir()
            dir_removed = True
        else:
            preserved = remaining
        return {'id': cid, 'deletedFiles': deleted_files, 'preservedFiles': preserved, 'dirRemoved': dir_removed}

    # Standard 1.x / 2.0 chat under DATA_ROOT\chats\<id>
    if not re.fullmatch(r'[A-Za-z0-9_-]{6,64}', cid):
        raise ValueError('无效的会话 ID 格式')
    chats_root = cfg.CHATS_DIR.resolve()
    target_dir = cfg.CHATS_DIR / cid
    if ver._is_reparse(target_dir):
        raise ValueError('会话目录为符号链接，已拒绝删除')
    if target_dir.is_dir():
        resolved_dir = target_dir.resolve()
        if resolved_dir.parent != chats_root or resolved_dir == chats_root:
            raise ValueError('会话目录路径校验未通过，已拒绝删除')

        # Delete chat.json, 对话.md, *.part, and conversation attachment copies under chats/<id>/files/
        for child in list(resolved_dir.iterdir()):
            cname = child.name
            if cname in ('chat.json', '对话.md') or (cname.startswith('.') and cname.endswith('.part')):
                if _safe_unlink_file(child, resolved_dir):
                    deleted_files.append(cname)

        files_sub = resolved_dir / 'files'
        if files_sub.exists() and not ver._is_reparse(files_sub) and files_sub.is_dir():
            sub_removed = _safe_remove_dir_contents(files_sub, resolved_dir)
            deleted_files.extend(f'files/{x}' for x in sub_removed)
            if not any(files_sub.iterdir()):
                files_sub.rmdir()

        remaining = [p.name for p in resolved_dir.iterdir()]
        if not remaining:
            resolved_dir.rmdir()
            dir_removed = True
        else:
            preserved = remaining

    if clean_agy_session and agy_session_id:
        agy_removed = delete_agy_isolated_session_files(agy_session_id)
        deleted_files.extend(f'antigravity/{x}' for x in agy_removed)

    return {'id': cid, 'deletedFiles': deleted_files, 'preservedFiles': preserved, 'dirRemoved': dir_removed}
