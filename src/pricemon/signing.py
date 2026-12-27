"""Signed requests: Web Bot Auth (HTTP Message Signatures, RFC 9421, Ed25519), D-096.

Shopify asks every bot to say who it is with a signature and gives bots that do not sign
its strictest limits (its developer changelog of 7 May 2026). SteadyData's crawler,
SteadyDataBot, has one identity for all its tools: a public key directory on
steadydata.co and one private key. With that key in the environment variable
``STEADYDATA_WBA_PRIVATE_KEY`` a :class:`Signer` signs a request and names the bot in the
User-Agent; without it nothing changes.

A signature says who asks. It gives no right to go faster or to pass a rule: robots.txt
(also for the name SteadyDataBot), the pace, Retry-After and every stop stay as they are.

The key is never printed, logged or written: errors name the problem only, and a
``Signer`` shows its public key id.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import secrets
import time
from collections.abc import Callable, Mapping

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

KEY_ENV = "STEADYDATA_WBA_PRIVATE_KEY"
BOT_NAME = "SteadyDataBot"
BOT_USER_AGENT = f"{BOT_NAME}/1.0 (+https://steadydata.co/bot)"
SIGNATURE_AGENT = "https://steadydata.co"
LIFETIME_S = 60


class SigningError(Exception):
    """The key cannot be used. The message never holds any of it."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _nonce() -> str:
    return base64.b64encode(secrets.token_bytes(64)).decode("ascii")


def private_key(text: str) -> Ed25519PrivateKey:
    """The key from the base64 of its 32-byte seed, or from a private JWK."""
    value = text.strip()
    if value.startswith("{"):
        try:
            jwk = json.loads(value)
        except ValueError:
            raise SigningError("the signing key is not valid JSON") from None
        if jwk.get("kty") != "OKP" or jwk.get("crv") != "Ed25519" or not jwk.get("d"):
            raise SigningError("the signing key is not a private Ed25519 JWK")
        value = str(jwk["d"])
    compact = "".join(value.split()).replace("-", "+").replace("_", "/").rstrip("=")
    try:
        seed = base64.b64decode(compact + "=" * (-len(compact) % 4), validate=True)
    except (binascii.Error, ValueError):
        raise SigningError("the signing key is not base64") from None
    if len(seed) != 32:
        raise SigningError("the signing key is not a 32-byte Ed25519 seed")
    return Ed25519PrivateKey.from_private_bytes(seed)


class Signer:
    """Signs requests as SteadyDataBot."""

    __slots__ = ("_clock", "_key", "_nonce", "keyid", "public_key")

    def __init__(
        self,
        key: Ed25519PrivateKey,
        *,
        clock: Callable[[], float] = time.time,
        nonce: Callable[[], str] = _nonce,
    ) -> None:
        self._key = key
        self._clock = clock
        self._nonce = nonce
        self.public_key = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        # RFC 7638 thumbprint of the public key: the id in the key directory.
        jwk = json.dumps(
            {"crv": "Ed25519", "kty": "OKP", "x": _b64url(self.public_key)}, separators=(",", ":")
        )
        self.keyid = _b64url(hashlib.sha256(jwk.encode("ascii")).digest())

    def __repr__(self) -> str:
        return f"Signer(keyid={self.keyid!r})"

    def __reduce__(self) -> tuple[object, ...]:
        raise TypeError("a Signer holds a private key and cannot be pickled")

    def headers(self, authority: str) -> dict[str, str]:
        """The three signature headers of a request to ``authority`` (host[:port])."""
        created = int(self._clock())
        params = (
            f'("@authority" "signature-agent");created={created};keyid="{self.keyid}"'
            f';alg="ed25519";expires={created + LIFETIME_S};nonce="{self._nonce()}"'
            ';tag="web-bot-auth"'
        )
        base = (
            f'"@authority": {authority.lower()}\n'
            f'"signature-agent": "{SIGNATURE_AGENT}"\n'
            f'"@signature-params": {params}'
        )
        signature = base64.b64encode(self._key.sign(base.encode("ascii"))).decode("ascii")
        return {
            "Signature-Agent": f'"{SIGNATURE_AGENT}"',
            "Signature-Input": f"sig1={params}",
            "Signature": f"sig1=:{signature}:",
        }

    async def sign(self, request: httpx.Request) -> None:
        """An httpx request hook. It runs for every hop of a redirect too, so each
        request is signed for the host it goes to."""
        request.headers["User-Agent"] = BOT_USER_AGENT
        request.headers.update(self.headers(request.url.netloc.decode("ascii")))


def in_signed_half(store_id: str) -> bool:
    """The half of the stores that is read signed while the two are compared (D-096). A
    store's half never changes, so any run's request logs can be split again later."""
    return hashlib.sha256(f"D-096 {store_id}".encode()).digest()[0] % 2 == 1


def signer_from_env(env: Mapping[str, str] | None = None) -> Signer | None:
    """The signer of the key in the environment; None without one. A key that cannot be
    used raises :class:`SigningError`: a broken key is never a silent unsigned run."""
    text = (os.environ if env is None else env).get(KEY_ENV, "")
    return Signer(private_key(text)) if text.strip() else None
