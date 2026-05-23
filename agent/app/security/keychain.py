"""
Encryption key storage — backend-agnostic.
Switch KEYCHAIN_BACKEND in config:
  "file"        → plaintext file, chmod 600  ($0, default)
  "os_keychain" → macOS Keychain / Linux libsecret / Windows Credential Manager
No other code changes needed.
"""
import logging
from pathlib import Path
from app.config import settings

log = logging.getLogger("jobsmaticai.keychain")
SERVICE_NAME = "jobsmaticai"


def store_key(name: str, value: str) -> bool:
    """Store a secret. Returns True on success."""
    if settings.KEYCHAIN_BACKEND == "os_keychain":
        return _store_os(name, value)
    return _store_file(name, value)


def load_key(name: str) -> str | None:
    """Load a secret. Returns None if not found."""
    if settings.KEYCHAIN_BACKEND == "os_keychain":
        return _load_os(name)
    return _load_file(name)


# ── File backend (default) ────────────────────────────────────────────────────
def _key_path(name: str) -> Path:
    return settings.DATA_DIR / f".{name}"

def _store_file(name: str, value: str) -> bool:
    try:
        p = _key_path(name)
        p.write_text(value)
        p.chmod(0o600)
        return True
    except Exception as e:
        log.error(f"File keychain store failed: {e}")
        return False

def _load_file(name: str) -> str | None:
    p = _key_path(name)
    return p.read_text().strip() if p.exists() else None


# ── OS Keychain backend (upgrade) ─────────────────────────────────────────────
def _store_os(name: str, value: str) -> bool:
    try:
        import sys
        if sys.platform == "darwin":
            import subprocess
            subprocess.run([
                "security", "add-generic-password",
                "-s", SERVICE_NAME, "-a", name, "-w", value, "-U"
            ], check=True, capture_output=True)
            return True
        elif sys.platform.startswith("linux"):
            import secretstorage
            bus = secretstorage.dbus_init()
            col = secretstorage.get_default_collection(bus)
            col.create_item(name, {"service": SERVICE_NAME, "name": name}, value, replace=True)
            return True
        elif sys.platform == "win32":
            import keyring
            keyring.set_password(SERVICE_NAME, name, value)
            return True
    except Exception as e:
        log.warning(f"OS keychain unavailable ({e}) — falling back to file")
        return _store_file(name, value)
    return False

def _load_os(name: str) -> str | None:
    try:
        import sys
        if sys.platform == "darwin":
            import subprocess
            r = subprocess.run([
                "security", "find-generic-password",
                "-s", SERVICE_NAME, "-a", name, "-w"
            ], capture_output=True, text=True)
            return r.stdout.strip() if r.returncode == 0 else None
        elif sys.platform.startswith("linux"):
            import secretstorage
            bus = secretstorage.dbus_init()
            col = secretstorage.get_default_collection(bus)
            items = list(col.search_items({"service": SERVICE_NAME, "name": name}))
            return items[0].get_secret().decode() if items else None
        elif sys.platform == "win32":
            import keyring
            return keyring.get_password(SERVICE_NAME, name)
    except Exception as e:
        log.warning(f"OS keychain load failed ({e}) — trying file fallback")
        return _load_file(name)
    return None
