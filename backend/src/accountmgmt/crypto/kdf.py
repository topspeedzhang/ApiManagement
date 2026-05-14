"""
Argon2id-based key derivation.

Used for both the master password and the recovery phrase (V3.2 §5.2),
producing a per-purpose KEK (Key Encryption Key) that wraps the Master Key.

Parameters follow V3.2 §5.2: m=65536 (64 MiB), t=3, p=4.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from argon2.low_level import Type, hash_secret_raw

KEK_LENGTH_BYTES = 32  # 256-bit KEK
SALT_LENGTH_BYTES = 16


@dataclass(frozen=True)
class Argon2Params:
    """Argon2id parameters. See V3.2 §5.2."""

    memory_kib: int = 65536  # 64 MiB
    iterations: int = 3
    parallelism: int = 4
    salt_length: int = SALT_LENGTH_BYTES

    def to_dict(self) -> dict:
        return {
            "algorithm": "argon2id",
            "m": self.memory_kib,
            "t": self.iterations,
            "p": self.parallelism,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Argon2Params:
        if data.get("algorithm") != "argon2id":
            raise ValueError(f"Unsupported KDF algorithm: {data.get('algorithm')!r}")
        return cls(
            memory_kib=int(data["m"]),
            iterations=int(data["t"]),
            parallelism=int(data["p"]),
        )


ARGON2_DEFAULT_PARAMS = Argon2Params()


def generate_salt(length: int = SALT_LENGTH_BYTES) -> bytes:
    """Return a fresh random salt suitable for KDF."""
    return os.urandom(length)


def derive_kek(
    secret: bytes | str,
    salt: bytes,
    params: Argon2Params = ARGON2_DEFAULT_PARAMS,
) -> bytes:
    """
    Derive a 256-bit KEK from a user secret using Argon2id.

    Args:
        secret: master password (str/bytes) or recovery seed (bytes)
        salt: random salt (per-vault, per-secret)
        params: Argon2 parameters
    """
    if isinstance(secret, str):
        secret_bytes = secret.encode("utf-8")
    else:
        secret_bytes = secret

    if len(salt) < 8:
        raise ValueError(f"Salt too short: {len(salt)} bytes (need >= 8)")

    return hash_secret_raw(
        secret=secret_bytes,
        salt=salt,
        time_cost=params.iterations,
        memory_cost=params.memory_kib,
        parallelism=params.parallelism,
        hash_len=KEK_LENGTH_BYTES,
        type=Type.ID,
    )
