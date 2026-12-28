# -*- coding: utf-8 -*-
"""Decrypt-only migration for legacy encrypted device credentials.

Credentials are now stored in plaintext in config/devices.json (user
decision, 2026-12-28). This module only retains the ability to decrypt
legacy ``enc:v1:`` / ``enc:v2:`` values written by earlier versions so
they load transparently; the next save writes them back as plaintext.
Plaintext values pass through decrypt unchanged. Log masking lives in
core.logger.SensitiveDataFilter and is unaffected.
"""
import base64
import getpass
import hashlib
import hmac
import os
import platform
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
