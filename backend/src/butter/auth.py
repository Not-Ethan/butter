import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from fastapi import Depends, Header, HTTPException, status
from jwt import PyJWKClient

from butter.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClerkUser:
    clerk_user_id: str
    email: str | None = None


JwksResolver = Callable[[str], RSAPublicKey]


class ClerkAuth:
    def __init__(
        self,
        audience: str,
        jwks_resolver: JwksResolver,
    ) -> None:
        self._audience = audience
        self._resolve = jwks_resolver

    async def verify(self, token: str) -> ClerkUser:
        headers = jwt.get_unverified_header(token)
        kid = headers.get("kid")
        if not kid:
            raise jwt.InvalidTokenError("missing kid")
        key = self._resolve(kid)
        payload = jwt.decode(
            token,
            key=key,
            algorithms=["RS256"],
            audience=self._audience,
        )
        sub = payload.get("sub")
        if not sub:
            raise jwt.InvalidTokenError("missing sub claim")
        return ClerkUser(clerk_user_id=sub, email=payload.get("email"))


def _pyjwks_resolver(jwks_url: str) -> JwksResolver:
    client = PyJWKClient(jwks_url)

    def resolve(kid: str) -> RSAPublicKey:
        signing_key = client.get_signing_key(kid)
        return signing_key.key  # type: ignore[return-value]

    return resolve


@lru_cache(maxsize=1)
def get_clerk_auth() -> ClerkAuth:
    settings = get_settings()
    resolver = _pyjwks_resolver(settings.clerk_jwks_url)
    return ClerkAuth(audience=settings.clerk_audience, jwks_resolver=resolver)


async def require_user(
    authorization: str | None = Header(default=None),
    auth: ClerkAuth = Depends(get_clerk_auth),
) -> ClerkUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    token = authorization.split(" ", 1)[1]
    try:
        return await auth.verify(token)
    except jwt.PyJWTError as exc:
        logger.info("jwt verification failed: %s", exc)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "invalid or expired token"
        ) from exc
