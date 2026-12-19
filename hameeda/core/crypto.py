import base64
import hashlib
import hmac
import os
import threading
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

PREFIX = "enc:v1:"
NONCE_BYTES = 12


class DecryptionError(Exception):
    pass


@dataclass(frozen=True)
class Key:
    kid: str
    material: bytes

    @property
    def aead(self):
        return AESGCM(self.material)


def _derive(raw: str) -> bytes:
    raw = raw.strip()
    try:
        decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        if len(decoded) == 32:
            return decoded
    except (ValueError, TypeError):
        pass
    return hashlib.sha256(raw.encode()).digest()


def _kid(material: bytes) -> str:
    return hashlib.sha256(b"kid:" + material).hexdigest()[:8]


class Keyring:
    _lock = threading.Lock()
    _cache = None
    _cache_src = None

    @classmethod
    def load(cls):
        src = tuple(getattr(settings, "FIELD_ENCRYPTION_KEYS", ()) or ())
        if not src:
            if getattr(settings, "DEBUG", False) or getattr(settings, "TESTING", False):
                src = (hashlib.sha256(("dev:" + settings.SECRET_KEY).encode()).hexdigest(),)
            else:
                raise ImproperlyConfigured("FIELD_ENCRYPTION_KEYS must be set in production")
        with cls._lock:
            if cls._cache is None or cls._cache_src != src:
                keys = []
                for raw in src:
                    m = _derive(raw)
                    keys.append(Key(_kid(m), m))
                cls._cache, cls._cache_src = keys, src
            return cls._cache

    @classmethod
    def primary(cls) -> Key:
        return cls.load()[0]

    @classmethod
    def by_kid(cls, kid: str):
        for k in cls.load():
            if k.kid == kid:
                return k
        return None

    @classmethod
    def reset(cls):
        with cls._lock:
            cls._cache = None
            cls._cache_src = None


def is_encrypted(value) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(plaintext, aad: bytes = b"") -> str:
    if plaintext is None:
        return None
    if is_encrypted(plaintext):
        return plaintext
    key = Keyring.primary()
    nonce = os.urandom(NONCE_BYTES)
    ct = key.aead.encrypt(nonce, str(plaintext).encode("utf-8"), aad or None)
    return f"{PREFIX}{key.kid}:{base64.urlsafe_b64encode(nonce + ct).decode()}"


def decrypt(token, aad: bytes = b"") -> str:
    if token is None:
        return None
    if not is_encrypted(token):
        return token
    try:
        kid, blob = token[len(PREFIX):].split(":", 1)
        raw = base64.urlsafe_b64decode(blob.encode())
    except (ValueError, TypeError) as exc:
        raise DecryptionError("malformed ciphertext") from exc
    key = Keyring.by_kid(kid)
    if key is None:
        raise DecryptionError(f"unknown key id {kid}")
    try:
        return key.aead.decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], aad or None).decode("utf-8")
    except Exception as exc:
        raise DecryptionError("authentication failed") from exc


def needs_rotation(token) -> bool:
    if not is_encrypted(token):
        return token not in (None, "")
    kid = token[len(PREFIX):].split(":", 1)[0]
    return kid != Keyring.primary().kid


def rotate(token, aad: bytes = b"") -> str:
    if token in (None, ""):
        return token
    return encrypt(decrypt(token, aad), aad)


def blind_index(value: str, purpose: str = "default") -> str:
    if value is None:
        return ""
    key = hashlib.sha256(b"bidx:" + Keyring.primary().material + purpose.encode()).digest()
    return hmac.new(key, value.strip().lower().encode(), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest((a or "").encode(), (b or "").encode())


def hmac_sha256_hex(secret: str, payload: bytes) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def generate_token(nbytes: int = 32) -> str:
    return base64.urlsafe_b64encode(os.urandom(nbytes)).decode().rstrip("=")


def hash_secret(secret: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, 200_000)
    return "pbkdf2_sha256$200000$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_secret(secret: str, encoded: str) -> bool:
    try:
        algo, iters, salt_b64, dk_b64 = encoded.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", secret.encode(), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except (ValueError, TypeError):
        return False
