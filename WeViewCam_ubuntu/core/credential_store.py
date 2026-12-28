# -*- coding: utf-8 -*-
"""Machine-bound encryption for device credentials at rest (stdlib only).

v2 scheme (current): PBKDF2-HMAC-SHA256 derives ONE master key from the
machine identity (Windows MachineGuid / /etc/machine-id, fallback
MAC+hostname+user) or the WC_CREDENTIAL_KEY env override. The master key
is derived once per process and cached; each value gets a random nonce,
keystream = HMAC-SHA256(master, nonce||counter) XOR plaintext, plus an
HMAC tag (encrypt-then-MAC). Stored: ``enc:v2:<base64(nonce16||cipher||tag32)>``

v1 (legacy, decrypt-only): per-value salt + PBKDF2 per value. That cost
~80-200ms per password, so importing/saving 126 devices re-derived
thousands of times and froze the UI for minutes. v1 values still decrypt
and are migrated to v2 on next save. Values without a prefix are legacy
plaintext and pass through decrypt unchanged.

Protects against casual disclosure of config/devices.json; not a
substitute for OS account security (same user/machine can decrypt, by
design, for unattended login).
"""
import base64
import getpass
import hashlib
import hmac
import os
import platform
import secrets
import socket
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

PREFIX = "enc:v2:"
_LEGACY_PREFIX = "enc:v1:"
_ITERATIONS = 200_000
_MASTER_SALT = b"WC-Xininl credential master v2"
_SENSITIVE_KEYS = {"password", "passwd", "pwd", "gb_password", "secret", "token", "api_key"}

_identity_cache = None
_master_cache = {}  # identity -> key
_lock = threading.Lock()


def _machine_identity() -> str:
    global _identity_cache
    env = os.environ.get("WC_CREDENTIAL_KEY")
    if env:
        return env
    if _identity_cache is not None:
        return _identity_cache
    ident = ""
    if platform.system() == "Windows":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Cryptography") as k:
                ident = str(winreg.QueryValueEx(k, "MachineGuid")[0])
        except Exception:
            ident = ""
    else:
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                with open(p, encoding="utf-8") as f:
                    ident = f.read().strip()
                if ident:
                    break
            except OSError:
                continue
    if not ident:
        ident = f"{uuid.getnode():012x}"
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    _identity_cache = f"WC-Xininl|{ident}|{socket.gethostname()}|{user}"
    return _identity_cache


def _master_key() -> bytes:
    """PBKDF2 once per process (cached), not once per credential."""
    ident = _machine_identity()
    key = _master_cache.get(ident)
    if key is None:
        with _lock:
            key = _master_cache.get(ident)
            if key is None:
                key = hashlib.pbkdf2_hmac("sha256", ident.encode("utf-8"),
                                          _MASTER_SALT, _ITERATIONS, dklen=32)
                _master_cache.clear()
                _master_cache[ident] = key
    return key


def _derive_legacy(salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", _machine_identity().encode("utf-8"),
                               salt, _ITERATIONS, dklen=32)


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = b""
    counter = 0
    while len(out) < length:
        out += hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        counter += 1
    return out[:length]


def is_encrypted(value) -> bool:
    return isinstance(value, str) and value.startswith(("enc:v1:", PREFIX))


def is_legacy_encrypted(value) -> bool:
    return isinstance(value, str) and value.startswith(_LEGACY_PREFIX)


def encrypt(value: str) -> str:
    if not value or (isinstance(value, str) and value.startswith(PREFIX)):
        return value or ""
    # legacy v1 / plaintext input is (re)encrypted as v2
    if is_legacy_encrypted(value):
        value = decrypt(value)
    key = _master_key()
    nonce = secrets.token_bytes(16)
    plain = value.encode("utf-8")
    cipher = bytes(a ^ b for a, b in zip(plain, _keystream(key, nonce, len(plain))))
    tag = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()
    return PREFIX + base64.b64encode(nonce + cipher + tag).decode("ascii")


def decrypt(value: str) -> str:
    """Decrypt enc:v2/enc:v1; legacy plaintext passes through unchanged.
    Raises ValueError on tampered/corrupt ciphertext."""
    if not value or not is_encrypted(value):
        return value or ""
    if value.startswith(PREFIX):
        raw = base64.b64decode(value[len(PREFIX):])
        if len(raw) < 48:
            raise ValueError("ciphertext too short")
        nonce, cipher, tag = raw[:16], raw[16:-32], raw[-32:]
        key = _master_key()
    else:  # enc:v1 legacy: salt16 || nonce16 || cipher || tag32
        raw = base64.b64decode(value[len(_LEGACY_PREFIX):])
        if len(raw) < 64:
            raise ValueError("ciphertext too short")
        salt, nonce, cipher, tag = raw[:16], raw[16:32], raw[32:-32], raw[-32:]
        key = _derive_legacy(salt)
    expected = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("credential integrity check failed (wrong machine or tampered)")
    plain = bytes(a ^ b for a, b in zip(cipher, _keystream(key, nonce, len(cipher))))
    return plain.decode("utf-8")


def decrypt_many(values):
    """Decrypt a list in parallel (legacy v1 PBKDF2 releases the GIL).
    Failures become "" (same policy as device load)."""
    values = list(values)
    if len(values) < 8 or not any(is_legacy_encrypted(v) for v in values):
        out = []
        for v in values:
            try:
                out.append(decrypt(v))
            except Exception:
                out.append("")
        return out
    def _one(v):
        try:
            return decrypt(v)
        except Exception:
            return ""
    with ThreadPoolExecutor(max_workers=min(8, (os.cpu_count() or 4))) as ex:
        return list(ex.map(_one, values))


def encrypt_sensitive(obj):
    """Deep-copy obj encrypting values under sensitive keys (for extra dicts)."""
    if isinstance(obj, dict):
        return {k: (encrypt(v) if k.lower() in _SENSITIVE_KEYS and isinstance(v, str)
                    else encrypt_sensitive(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [encrypt_sensitive(v) for v in obj]
    return obj


def decrypt_sensitive(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k.lower() in _SENSITIVE_KEYS and isinstance(v, str):
                try:
                    out[k] = decrypt(v)
                except Exception:
                    out[k] = ""
            else:
                out[k] = decrypt_sensitive(v)
        return out
    if isinstance(obj, list):
        return [decrypt_sensitive(v) for v in obj]
    return obj
