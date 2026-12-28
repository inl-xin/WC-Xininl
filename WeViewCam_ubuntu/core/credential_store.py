# -*- coding: utf-8 -*-
"""Machine-bound encryption for device credentials at rest (stdlib only).

Scheme: PBKDF2-HMAC-SHA256 derives a key from a machine identity
(Windows MachineGuid / /etc/machine-id, fallback MAC+hostname+user)
or the WC_CREDENTIAL_KEY env override. Each value gets a random salt
and nonce; the keystream is HMAC-SHA256 in counter mode XORed with the
plaintext, with an HMAC tag for tamper detection (encrypt-then-MAC).

Stored format: ``enc:v1:<base64(salt16 || nonce16 || ciphertext || tag32)>``
Values without the prefix are legacy plaintext and pass through decrypt
unchanged, so old config files migrate transparently on next save.
This protects against casual disclosure of config/devices.json; it is
not a substitute for OS account security (anyone running as the same
user on the same machine can decrypt, by design, for unattended login).
"""
import base64
import getpass
import hashlib
import hmac
import os
import platform
import secrets
import socket
import uuid

PREFIX = "enc:v1:"
_ITERATIONS = 200_000
_SENSITIVE_KEYS = {"password", "passwd", "pwd", "gb_password", "secret", "token", "api_key"}


def _machine_identity() -> str:
    env = os.environ.get("WC_CREDENTIAL_KEY")
    if env:
        return env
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
    return f"WC-Xininl|{ident}|{socket.gethostname()}|{user}"


def _derive(salt: bytes) -> bytes:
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
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(value: str) -> str:
    if not value or is_encrypted(value):
        return value or ""
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(16)
    key = _derive(salt)
    plain = value.encode("utf-8")
    cipher = bytes(a ^ b for a, b in zip(plain, _keystream(key, nonce, len(plain))))
    tag = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()
    return PREFIX + base64.b64encode(salt + nonce + cipher + tag).decode("ascii")


def decrypt(value: str) -> str:
    """Decrypt an enc:v1 value; legacy plaintext passes through unchanged.
    Raises ValueError on tampered/corrupt ciphertext."""
    if not value or not is_encrypted(value):
        return value or ""
    raw = base64.b64decode(value[len(PREFIX):])
    if len(raw) < 64:
        raise ValueError("ciphertext too short")
    salt, nonce, cipher, tag = raw[:16], raw[16:32], raw[32:-32], raw[-32:]
    key = _derive(salt)
    expected = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("credential integrity check failed (wrong machine or tampered)")
    plain = bytes(a ^ b for a, b in zip(cipher, _keystream(key, nonce, len(cipher))))
    return plain.decode("utf-8")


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
