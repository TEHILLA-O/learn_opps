"""Tool signing keys.

The RSA key pair is generated with the cryptography library. LearnOps does not
implement signature primitives itself. PyJWT verifies and signs tokens.
"""

from __future__ import annotations

import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import get_settings

KID = "learnops-1"


def _pem_private(key: rsa.RSAPrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _pem_public(key: rsa.RSAPrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def ensure_tool_keys() -> tuple[bytes, bytes]:
    settings = get_settings()
    directory = settings.resolved_key_dir
    directory.mkdir(parents=True, exist_ok=True)
    private_path = directory / "tool_private.pem"
    public_path = directory / "tool_public.pem"
    if not private_path.exists():
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_path.write_bytes(_pem_private(key))
        public_path.write_bytes(_pem_public(key))
    return private_path.read_bytes(), public_path.read_bytes()


def jwks() -> dict:
    from jwt.algorithms import RSAAlgorithm

    _private, public = ensure_tool_keys()
    public_key = serialization.load_pem_public_key(public)
    jwk = json.loads(RSAAlgorithm.to_jwk(public_key))
    jwk["kid"] = KID
    jwk["alg"] = "RS256"
    jwk["use"] = "sig"
    return {"keys": [jwk]}


def key_dir_override(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
