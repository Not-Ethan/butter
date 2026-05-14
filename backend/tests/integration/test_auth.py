from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from butter.auth import ClerkAuth, ClerkUser


def _make_keypair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, private.public_key()


async def test_valid_token_returns_clerk_user():
    private, public = _make_keypair()
    token = jwt.encode(
        {
            "sub": "user_abc",
            "email": "agent@example.com",
            "aud": "butter",
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()),
        },
        private,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )

    auth = ClerkAuth(audience="butter", jwks_resolver=lambda kid: public)
    user = await auth.verify(token)
    assert isinstance(user, ClerkUser)
    assert user.clerk_user_id == "user_abc"
    assert user.email == "agent@example.com"


async def test_expired_token_is_rejected():
    private, public = _make_keypair()
    token = jwt.encode(
        {
            "sub": "user_abc",
            "email": "x@example.com",
            "aud": "butter",
            "iat": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp()),
        },
        private,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )

    auth = ClerkAuth(audience="butter", jwks_resolver=lambda kid: public)
    with pytest.raises(jwt.ExpiredSignatureError):
        await auth.verify(token)
