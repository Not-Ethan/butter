from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from butter.auth import ClerkAuth, ClerkUser


def _make_keypair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, private.public_key()


def _encode(
    private,
    *,
    sub: str | None = "user_abc",
    email: str | None = "agent@example.com",
    aud: str = "butter",
    iat_offset_s: int = 0,
    exp_offset_s: int = 300,
    kid: str | None = "test-key",
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, object] = {
        "aud": aud,
        "iat": int((now + timedelta(seconds=iat_offset_s)).timestamp()),
        "exp": int((now + timedelta(seconds=exp_offset_s)).timestamp()),
    }
    if sub is not None:
        payload["sub"] = sub
    if email is not None:
        payload["email"] = email
    headers: dict[str, object] = {}
    if kid is not None:
        headers["kid"] = kid
    return jwt.encode(payload, private, algorithm="RS256", headers=headers)


async def test_valid_token_returns_clerk_user():
    private, public = _make_keypair()
    token = _encode(private)

    auth = ClerkAuth(audience="butter", jwks_resolver=lambda kid: public)
    user = await auth.verify(token)
    assert isinstance(user, ClerkUser)
    assert user.clerk_user_id == "user_abc"
    assert user.email == "agent@example.com"


async def test_expired_token_is_rejected():
    private, public = _make_keypair()
    token = _encode(private, iat_offset_s=-3600, exp_offset_s=-60)

    auth = ClerkAuth(audience="butter", jwks_resolver=lambda kid: public)
    with pytest.raises(jwt.ExpiredSignatureError):
        await auth.verify(token)


async def test_wrong_audience_is_rejected():
    private, public = _make_keypair()
    token = _encode(private, aud="other-app")

    auth = ClerkAuth(audience="butter", jwks_resolver=lambda kid: public)
    with pytest.raises(jwt.InvalidAudienceError):
        await auth.verify(token)


async def test_missing_kid_header_is_rejected():
    private, public = _make_keypair()
    token = _encode(private, kid=None)

    auth = ClerkAuth(audience="butter", jwks_resolver=lambda kid: public)
    with pytest.raises(jwt.InvalidTokenError, match="missing kid"):
        await auth.verify(token)


async def test_missing_sub_claim_is_rejected():
    private, public = _make_keypair()
    token = _encode(private, sub=None)

    auth = ClerkAuth(audience="butter", jwks_resolver=lambda kid: public)
    with pytest.raises(jwt.InvalidTokenError, match="missing sub"):
        await auth.verify(token)


async def test_email_defaults_to_none_when_missing():
    private, public = _make_keypair()
    token = _encode(private, email=None)

    auth = ClerkAuth(audience="butter", jwks_resolver=lambda kid: public)
    user = await auth.verify(token)
    assert user.clerk_user_id == "user_abc"
    assert user.email is None
