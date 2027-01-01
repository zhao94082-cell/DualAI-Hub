"""Optional local client handshake. Does not submit prompts or print identifiers."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import config_store as cfg
import permissions
import protocols


def main():
    gate = permissions.PermissionGate(lambda *a, **k: None)
    failed = False
    for name, cls in [('Codex', protocols.CodexAppServerClient), ('Antigravity', protocols.AgyAcpClient)]:
        client = cls(gate)
        try:
            client.ensure_connected()
            print(name, 'initialize OK', flush=True)
            if name == 'Codex':
                account = client.rpc.call('account/read', {'refreshToken':False}, timeout=10)
                print(name, 'account detected', bool(account.get('account')))
                result = client.rpc.call('model/list', {}, timeout=25)
                count = len(result.get('data') or [])
            else:
                sid, meta = client.ensure_session(None, str(cfg.CHAT_EMPTY_DIR))
                try:
                    count = len(meta.get('models', {}).get('availableModels') or [])
                    for option in meta.get('configOptions', []):
                        if option.get('id') == 'model':
                            count = max(count, len(option.get('options', [])))
                    client._apply_config(sid, meta, '', '', 'plan')
                    print(name, 'plan mode OK')
                finally:
                    client.rpc.call('session/close', {'sessionId': sid}, timeout=10)
            print(name, 'models', count)
            failed |= not count
        except Exception as error:
            failed = True
            print(name, 'check failed', type(error).__name__, 'Check installation, sign-in and client compatibility.')
        finally:
            client.close()
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
