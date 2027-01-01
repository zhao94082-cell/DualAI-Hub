# -*- coding: utf-8 -*-
"""Real-project file coordination, write locking, content-addressed version backups,
diff generation, conflict detection, and safe version restore."""
from __future__ import annotations
import difflib, hashlib, json, os, re, shutil, stat, threading
from pathlib import Path
import config_store as cfg

SKIP_DIRS = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', '.pytest_cache', '.mypy_cache', 'ebwebview', '$recycle.bin', 'system volume information'}
TEXT_EXTS = {
    '.txt', '.md', '.markdown', '.csv', '.tsv', '.py', '.js', '.jsx', '.mjs', '.cjs',
    '.ts', '.tsx', '.css', '.scss', '.html', '.htm', '.xml', '.json', '.jsonl',
    '.yaml', '.yml', '.toml', '.ini', '.cfg', '.sql', '.r', '.rmd', '.qmd', '.tex',
    '.bib', '.java', '.c', '.cpp', '.cs', '.h', '.hpp', '.rs', '.go', '.rb', '.php',
    '.sh', '.ps1', '.bat', '.cmd', '.svg', '.log', '.srt', '.vtt',
}
MAX_BACKUP_BYTES = 50 * 1024 * 1024  # 50 MB per file for content-addressed backup (does NOT block AI from working on larger files)
MAX_DIFF_BYTES = 2 * 1024 * 1024

OBJECTS_DIR = cfg.root_dir('work', 'desktop', '文件备份', 'v2', 'objects')
SNAPSHOTS_DIR = cfg.root_dir('work', 'desktop', '文件备份', 'v2', 'snapshots')
HISTORY_INDEX = cfg.V2_BACKUPS_DIR / 'file-history.jsonl'


def _is_reparse(p: Path) -> bool:
    try:
        return p.is_symlink() or p.is_junction() or (
            p.exists() and bool(p.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        )
    except Exception:
        return False


def validate_project_dir(path_str: str | Path) -> Path:
    p = Path(path_str)
    if not p.is_absolute() or len(p.parts) <= 1 or len(p.drive) != 2 or not p.is_dir():
        raise ValueError('请选择有效的本地项目文件夹（不可选择磁盘根目录）。')
    rp = p.resolve()
    if _is_reparse(p) or _is_reparse(rp):
        raise ValueError('不支持符号链接或联接目录。')
    if cfg.ROOT.is_relative_to(rp) or (rp.is_relative_to(cfg.ROOT) and not rp.is_relative_to(cfg.DEFAULT_PROJECT)):
        raise ValueError('请选用独立项目或默认文件工作区。')
    # Protect Collaboration Hub internal directories
    for forbidden in ('app', 'chats', 'work', 'checks', 'runs'):
        if rp == (cfg.ROOT / forbidden) or rp.is_relative_to(cfg.ROOT / forbidden):
            raise ValueError('不能选择协作中心内部程序或数据目录。')
    if rp == cfg.ROOT:
        raise ValueError('请选择项目子目录（例如 outputs\\文件工作区），不要直接选协作中心根目录。')
    # Protect Windows system directories
    for env_k in ('WINDIR', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData'):
        v = os.environ.get(env_k)
        if v:
            try:
                if rp.is_relative_to(Path(v).resolve()):
                    raise ValueError('不能将系统目录设为项目目录。')
            except ValueError:
                raise
            except Exception:
                pass
    return rp


def choose_directory_dialog(start: str | Path) -> str:
    import tkinter as tk
    from tkinter.filedialog import askdirectory
    win = tk.Tk()
    win.withdraw()
    win.attributes('-topmost', True)
    try:
        path = askdirectory(parent=win, initialdir=str(start), mustexist=True, title='选择允许双 AI 协作的项目文件夹')
    finally:
        win.destroy()
    return str(validate_project_dir(path)) if path else ''


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open('rb') as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def store_blob(p: Path, digest: str | None = None) -> str:
    """Content-addressed deduplicated backup under DATA_ROOT\\work\\desktop\\文件备份\\v2\\objects."""
    try:
        size = p.stat().st_size
        if size > MAX_BACKUP_BYTES:
            return ''
        sha = digest or sha256_file(p)
        dst = OBJECTS_DIR / sha[:2] / sha
        if not dst.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(f'.{cfg.uid(8)}.tmp')
            shutil.copy2(p, tmp)
            os.replace(tmp, dst)
        return sha
    except Exception:
        return ''


def read_blob(sha: str) -> bytes | None:
    if not isinstance(sha, str) or not re.fullmatch(r'[a-f0-9]{64}', sha):
        return None
    p = (OBJECTS_DIR / sha[:2] / sha).resolve()
    if not p.is_relative_to(OBJECTS_DIR.resolve()):
        return None
    if not p.is_file() or p.stat().st_size > MAX_BACKUP_BYTES:
        return None
    data = p.read_bytes()
    return data if hashlib.sha256(data).hexdigest() == sha else None


def decode_text_bytes(data: bytes) -> str:
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf16', 'replace')
    if data.startswith(b'\xef\xbb\xbf'):
        return data.decode('utf-8-sig', 'replace')
    try:
        return data.decode('utf8')
    except UnicodeDecodeError:
        return data.decode('gb18030', 'replace')


def scan_project_state(project_dir: Path, backup_existing: bool = True) -> dict[str, dict]:
    """Scan project directory without arbitrary file-type or 256MB caps."""
    state: dict[str, dict] = {}
    root = project_dir.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d.casefold() not in SKIP_DIRS and not _is_reparse(Path(dirpath) / d)]
        for fn in filenames:
            p = Path(dirpath) / fn
            if _is_reparse(p):
                continue
            try:
                st = p.stat()
                rel = p.relative_to(root).as_posix()
                rec = {'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'sha': ''}
                if st.st_size <= MAX_BACKUP_BYTES:
                    sha = sha256_file(p)
                    rec['sha'] = sha
                    if backup_existing:
                        store_blob(p, sha)
                state[rel] = rec
            except Exception:
                continue
    return state


def make_unified_diff(rel: str, before_bytes: bytes | None, after_bytes: bytes | None) -> str:
    ext = Path(rel).suffix.lower()
    if ext not in TEXT_EXTS:
        return ''
    if (before_bytes and len(before_bytes) > MAX_DIFF_BYTES) or (after_bytes and len(after_bytes) > MAX_DIFF_BYTES):
        return '[文本较大，略过内联差异预览]'
    a_lines = decode_text_bytes(before_bytes).splitlines(keepends=True) if before_bytes is not None else []
    b_lines = decode_text_bytes(after_bytes).splitlines(keepends=True) if after_bytes is not None else []
    diff = list(difflib.unified_diff(a_lines, b_lines, fromfile=f'修改前/{rel}', tofile=f'修改后/{rel}', n=3))
    out = ''.join(diff)
    if len(out) > 24000:
        out = out[:24000] + '\n...（差异已截断，完整版本已备份）'
    return out


class ProjectLockManager:
    """Per-project reader/writer coordination so parallel turns never silently overwrite each other."""

    def __init__(self):
        self._guard = threading.Lock()
        self._locks: dict[str, threading.RLock] = {}
        self._owners: dict[str, str] = {}

    def acquire_write(self, project_dir: str, owner: str, timeout: float = 120.0) -> bool:
        key = str(Path(project_dir).resolve()).casefold()
        with self._guard:
            lk = self._locks.setdefault(key, threading.RLock())
        ok = lk.acquire(timeout=timeout)
        if ok:
            with self._guard:
                self._owners[key] = owner
        return ok

    def release_write(self, project_dir: str) -> None:
        key = str(Path(project_dir).resolve()).casefold()
        with self._guard:
            lk = self._locks.get(key)
            self._owners.pop(key, None)
        if lk:
            try:
                lk.release()
            except RuntimeError:
                pass

    def current_owner(self, project_dir: str) -> str:
        key = str(Path(project_dir).resolve()).casefold()
        with self._guard:
            return self._owners.get(key, '')


class TurnFileTracker:
    """Captures before/after snapshots for a single AI turn, produces change cards, diffs, and version history."""

    def __init__(self, project_dir: str, chat_id: str, who: str, writable: bool):
        self.project = validate_project_dir(project_dir)
        self.chat_id = chat_id
        self.who = who
        self.writable = writable
        self.snap_id = f"{cfg.now_iso().replace(':', '').replace('-', '')[:15]}-{who}-{cfg.uid(6)}"
        self.before: dict[str, dict] = {}
        self.started_at = cfg.now_iso()

    def begin(self) -> None:
        self.before = scan_project_state(self.project, backup_existing=self.writable)

    def finish(self) -> list[dict]:
        after = scan_project_state(self.project, backup_existing=True)
        changes: list[dict] = []
        all_rels = sorted(set(self.before.keys()) | set(after.keys()))
        for rel in all_rels:
            b = self.before.get(rel)
            a = after.get(rel)
            abs_path = str((self.project / rel).resolve())
            if b is None and a is not None:
                after_bytes = read_blob(a['sha']) if a['sha'] else None
                diff_txt = make_unified_diff(rel, b'', after_bytes) if after_bytes is not None else ''
                changes.append({
                    'id': cfg.uid(10),
                    'snapId': self.snap_id,
                    'path': abs_path,
                    'rel': rel,
                    'type': '新建',
                    'who': self.who,
                    'time': cfg.now_iso(),
                    'beforeSha': '',
                    'afterSha': a['sha'],
                    'size': a['size'],
                    'diff': diff_txt,
                    'backup': bool(a['sha']),
                })
            elif b is not None and a is None:
                before_bytes = read_blob(b['sha']) if b['sha'] else None
                diff_txt = make_unified_diff(rel, before_bytes, b'') if before_bytes is not None else ''
                changes.append({
                    'id': cfg.uid(10),
                    'snapId': self.snap_id,
                    'path': abs_path,
                    'rel': rel,
                    'type': '删除',
                    'who': self.who,
                    'time': cfg.now_iso(),
                    'beforeSha': b['sha'],
                    'afterSha': '',
                    'size': 0,
                    'diff': diff_txt,
                    'backup': bool(b['sha']),
                })
            elif b is not None and a is not None:
                changed = (b['sha'] != a['sha']) if (b['sha'] and a['sha']) else (b['size'] != a['size'] or b['mtime_ns'] != a['mtime_ns'])
                if changed:
                    before_bytes = read_blob(b['sha']) if b['sha'] else None
                    after_bytes = read_blob(a['sha']) if a['sha'] else None
                    diff_txt = make_unified_diff(rel, before_bytes, after_bytes)
                    changes.append({
                        'id': cfg.uid(10),
                        'snapId': self.snap_id,
                        'path': abs_path,
                        'rel': rel,
                        'type': '修改',
                        'who': self.who,
                        'time': cfg.now_iso(),
                        'beforeSha': b['sha'],
                        'afterSha': a['sha'],
                        'size': a['size'],
                        'diff': diff_txt,
                        'backup': bool(b['sha']),
                    })

        if changes:
            snap_meta = {
                'snapId': self.snap_id,
                'chatId': self.chat_id,
                'who': self.who,
                'project': str(self.project),
                'time': cfg.now_iso(),
                'changes': changes,
            }
            cfg.atomic_write(SNAPSHOTS_DIR / f'{self.snap_id}.json', json.dumps(snap_meta, ensure_ascii=False, indent=2))
            with HISTORY_INDEX.open('a', encoding='utf8') as f:
                for c in changes:
                    f.write(cfg.pack({
                        'snapId': self.snap_id,
                        'chatId': self.chat_id,
                        'who': self.who,
                        'project': str(self.project),
                        'path': c['path'],
                        'rel': c['rel'],
                        'type': c['type'],
                        'time': c['time'],
                        'beforeSha': c['beforeSha'],
                        'afterSha': c['afterSha'],
                        'size': c['size'],
                    }) + '\n')
        return changes


def list_file_versions(path_str: str | None = None, project_dir: str | None = None, limit: int = 80) -> list[dict]:
    if not HISTORY_INDEX.is_file():
        return []
    out = []
    target_path = str(Path(path_str).resolve()).casefold() if path_str else ''
    target_proj = str(Path(project_dir).resolve()).casefold() if project_dir else ''
    for line in HISTORY_INDEX.read_text('utf8', errors='replace').splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if target_path and str(rec.get('path', '')).casefold() != target_path:
            continue
        if target_proj and str(rec.get('project', '')).casefold() != target_proj:
            continue
        out.append(rec)
    latest = out[::-1][:limit]
    current = {}
    for item in latest:
        path = Path(item['path'])
        if path not in current:
            try:
                if not target_proj or not path.resolve().is_relative_to(Path(target_proj)) or _is_reparse(path):
                    current[path] = None
                elif not path.exists():
                    current[path] = ''
                elif path.is_file() and path.stat().st_size <= MAX_BACKUP_BYTES:
                    current[path] = sha256_file(path)
                else:
                    current[path] = None
            except OSError:
                current[path] = None
        item['currentSha'] = current[path]
    return latest


def restore_file_version(path_str: str, target_sha: str, expected_current_sha: str | None = None,
                         allowed_project: str | None = None) -> dict:
    """Restore a file to a backed-up SHA-256 content blob after safety & conflict checks."""
    p = Path(path_str)
    if not p.is_absolute():
        raise ValueError('文件路径无效')
    rp = p.resolve()
    if _is_reparse(p) or _is_reparse(rp):
        raise ValueError('禁止恢复到符号链接目标')
    if allowed_project:
        proj = validate_project_dir(allowed_project)
        if not rp.is_relative_to(proj):
            raise ValueError('只能恢复当前授权项目目录内的文件')
    else:
        validate_project_dir(rp.parent)

    data = read_blob(target_sha)
    if data is None:
        raise ValueError('未找到该历史版本的有效备份内容（SHA 校验未通过），无法恢复')

    # Conflict check & mandatory pre-restore backup
    pre_backup_sha = ''
    if expected_current_sha is None or (not rp.is_file() and expected_current_sha):
        raise ValueError('当前文件状态已改变，请重新打开版本列表。')
    if rp.is_file():
        cur_sha = sha256_file(rp)
        if cur_sha != expected_current_sha:
            raise ValueError('检测到文件已被外部修改（哈希不一致），已中止恢复以防覆盖。请先刷新版本列表再确认。')
        pre_backup_sha = store_blob(rp, cur_sha)
        if not pre_backup_sha or read_blob(pre_backup_sha) is None:
            raise ValueError('恢复前备份当前文件失败（文件过大或不可读），为防数据丢失已中止恢复。')

    rp.parent.mkdir(parents=True, exist_ok=True)
    tmp = rp.with_name(f'.restore-{cfg.uid(8)}.tmp')
    try:
        with tmp.open('xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if expected_current_sha:
            if not rp.is_file() or sha256_file(rp) != expected_current_sha:
                raise ValueError('文件在恢复过程中已改变，操作已中止。')
            os.replace(tmp, rp)
        else:
            # Windows rename refuses to replace a file created during restore.
            os.rename(tmp, rp)
    finally:
        if tmp.is_file():
            tmp.unlink(missing_ok=True)

    # Record restore event in history index
    rec = {
        'snapId': 'restore-' + cfg.uid(8),
        'chatId': '',
        'who': '用户恢复',
        'project': str(proj if allowed_project else rp.parent),
        'path': str(rp),
        'rel': str(rp.relative_to(proj)) if allowed_project else rp.name,
        'type': '恢复',
        'time': cfg.now_iso(),
        'beforeSha': pre_backup_sha,
        'afterSha': target_sha,
        'size': len(data),
    }
    with HISTORY_INDEX.open('a', encoding='utf8') as f:
        f.write(cfg.pack(rec) + '\n')
    return {'path': str(rp), 'restoredSha': target_sha, 'previousBackupSha': pre_backup_sha}
