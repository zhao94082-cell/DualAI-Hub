"""Make a source-only preview archive from a fixed list. Run from any directory."""
from pathlib import Path
import hashlib
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = """
.gitignore .gitattributes .github/workflows/windows.yml
LICENSE README.md README.en.md REVIEW.md SECURITY.md THIRD_PARTY.md
preview.png build.ps1 verify.ps1 tools/package_source.py
app/Desktop.cs app/capabilities.py app/collaboration.py app/config_store.py
app/engine.py app/index.html app/permissions.py app/protocols.py app/ui.js app/versions.py
tests/test_hub.py tests/test_release.py tests/probe_clients.py
""".split()
PRIVATE = re.compile(
    r"(?i)(?:[a-z]:[\\/](?:users|AI_Collaboration|codex|software|documents and settings)[\\/]"
    r"|(?:gh[pousr]_|github_pat_|sk-)[\w-]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    r"|[\w.+-]+@(?:gmail|outlook|hotmail)\.com|(?:bearer\s+)[a-z0-9._-]{20,})"
)


def collect():
    result = {}
    for name in FILES:
        file = ROOT / name
        if not file.is_file() or file.resolve() != file or file.is_symlink():
            raise ValueError(f'Missing or linked source file: {name}')
        raw = file.read_bytes()
        if name == 'preview.png':
            if not raw.startswith(b'\x89PNG\r\n\x1a\n') or not raw.endswith(b'IEND\xaeB\x60\x82'):
                raise ValueError('Invalid preview')
        else:
            text = raw.decode('utf-8').replace('\r\n', '\n')
            if PRIVATE.search(text):
                raise ValueError(f'Check personal or credential-like data in {name}')
            if name.endswith('.py'):
                compile(text, name, 'exec')
            if name.endswith('.md'):
                for link in re.findall(r'\]\(([^)]+)\)', text):
                    if '://' not in link and link.split('#')[0] not in FILES:
                        raise ValueError(f'Broken local link in {name}: {link}')
            raw = text.encode('utf-8')
        result[name] = raw
    return result


def main():
    items = collect()
    dest = ROOT / 'DualAI-Hub-2.0-preview-source.zip'
    with zipfile.ZipFile(dest, 'w') as archive:
        for name, data in sorted(items.items()):
            info = zipfile.ZipInfo('DualAI-Hub/' + name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(dest) as archive:
        if archive.testzip() or len(archive.namelist()) != len(items):
            raise ValueError('Unexpected archive contents')
        for name, data in items.items():
            if archive.read('DualAI-Hub/' + name) != data:
                raise ValueError(f'Changed archive entry: {name}')
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix('.zip.sha256').write_text(f'{digest}  {dest.name}\n', encoding='ascii', newline='\n')
    print(f'{len(items)} verified source files, SHA-256 {digest}')


if __name__ == '__main__':
    main()
