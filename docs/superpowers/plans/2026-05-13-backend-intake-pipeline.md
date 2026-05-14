# Backend + Intake Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the backend foundation and intake pipeline that turns multimodal deal artifacts (text, PDFs, images) into a typed `Deal` record with per-field provenance and surfaced conflicts.

**Architecture:** Python FastAPI service backed by Postgres (SQLAlchemy 2.0 async + Alembic). Clerk-issued JWTs for auth. Cloudflare R2 (S3-compatible) for artifact storage. Anthropic Claude with tool use + prompt caching for per-document classification and structured extraction. Per-document extractions run in parallel, then a deterministic merger combines partials and surfaces conflicts; an LLM tiebreaker handles cosmetic variants only (never substantive conflicts).

**Tech Stack:** Python 3.12, uv (deps), FastAPI, SQLAlchemy 2.0 async, asyncpg, Alembic, Pydantic v2, pydantic-settings, anthropic SDK, boto3 (R2), PyJWT + cryptography (Clerk JWKS), pytest + pytest-asyncio + httpx, respx (HTTP mocking), ruff.

---

## File structure

Backend lives under `backend/` in the repo root. Frontend (Plan 3) will live under `frontend/`.

```
backend/
├── pyproject.toml
├── alembic.ini
├── docker-compose.yml          # local Postgres for dev/tests
├── .env.example
├── alembic/
│   ├── env.py
│   └── versions/               # migrations
├── src/butter/
│   ├── __init__.py
│   ├── main.py                 # FastAPI app factory + lifespan
│   ├── config.py               # pydantic-settings
│   ├── db.py                   # async engine + session
│   ├── auth.py                 # Clerk JWT verification dependency
│   ├── storage.py              # R2 client + signed URLs
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py             # SQLAlchemy DeclarativeBase + timestamps
│   │   ├── user.py
│   │   ├── deal.py             # JSONB-heavy Deal row
│   │   └── document.py
│   ├── schemas/                # Pydantic v2 wire types
│   │   ├── __init__.py
│   │   ├── deal.py             # Deal, DealFacts, Party, Property, Terms, Provenance
│   │   └── document.py
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── client.py           # anthropic wrapper with caching helpers
│   │   └── prompts.py          # system prompts (cached prefixes)
│   ├── intake/
│   │   ├── __init__.py
│   │   ├── classifier.py       # classify doc type
│   │   ├── extractor.py        # extract DealFacts from one doc
│   │   ├── orchestrator.py     # parallel run across multiple docs
│   │   ├── merger.py           # deterministic merge + conflict detection
│   │   └── tiebreaker.py       # LLM resolution of cosmetic variants
│   └── routes/
│       ├── __init__.py
│       ├── health.py
│       ├── deals.py            # POST/GET/PATCH /deals
│       └── documents.py        # POST /deals/{id}/artifacts
└── tests/
    ├── conftest.py             # fixtures: app, db, mocked anthropic
    ├── fixtures/
    │   ├── docs/               # sample MLS sheet, pre-approval, business card image
    │   └── responses/          # recorded Anthropic responses (JSON)
    ├── unit/
    │   ├── test_classifier.py
    │   ├── test_extractor.py
    │   ├── test_merger.py
    │   ├── test_tiebreaker.py
    │   └── test_orchestrator.py
    └── integration/
        ├── test_health.py
        ├── test_deals.py
        ├── test_documents.py
        ├── test_intake.py
        └── test_correction.py
```

Each module has a single responsibility. The intake package is the heart — five focused modules with clear seams (`classifier`, `extractor`, `orchestrator`, `merger`, `tiebreaker`). Routes are thin HTTP layers that delegate to intake + models.

---

## Task 1: Project scaffold + health endpoint

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/src/butter/__init__.py`
- Create: `backend/src/butter/main.py`
- Create: `backend/src/butter/routes/__init__.py`
- Create: `backend/src/butter/routes/health.py`
- Create: `backend/tests/__init__.py`
- Create: `backend/tests/conftest.py`
- Create: `backend/tests/integration/__init__.py`
- Create: `backend/tests/integration/test_health.py`
- Create: `backend/.gitignore`

- [ ] **Step 1: Create pyproject.toml with initial deps**

`backend/pyproject.toml`:
```toml
[project]
name = "butter"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.32",
    "pydantic>=2.9",
    "pydantic-settings>=2.6",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.24",
    "httpx>=0.28",
    "ruff>=0.7",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
pythonpath = ["src"]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py312"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

- [ ] **Step 2: Install deps with uv**

From `backend/`:
```bash
uv venv
uv pip install -e ".[dev]"
```
Expected: virtualenv created in `.venv/`, deps installed without errors.

- [ ] **Step 3: Write `.gitignore`**

`backend/.gitignore`:
```
.venv/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/
.env
.coverage
htmlcov/
dist/
*.egg-info/
```

- [ ] **Step 4: Write the failing health test**

`backend/tests/integration/test_health.py`:
```python
import pytest
from httpx import ASGITransport, AsyncClient

from butter.main import create_app


@pytest.mark.asyncio
async def test_health_returns_ok():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
```

`backend/tests/conftest.py`:
```python
import pytest


@pytest.fixture(autouse=True)
def _silence_anyio(monkeypatch):
    yield
```

- [ ] **Step 5: Run the test to verify it fails**

From `backend/`:
```bash
uv run pytest tests/integration/test_health.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'butter.main'`.

- [ ] **Step 6: Implement minimal app + health route**

`backend/src/butter/__init__.py`:
```python
__version__ = "0.1.0"
```

`backend/src/butter/routes/__init__.py`:
```python
```

`backend/src/butter/routes/health.py`:
```python
from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

`backend/src/butter/main.py`:
```python
from fastapi import FastAPI

from butter.routes import health


def create_app() -> FastAPI:
    app = FastAPI(title="butter", version="0.1.0")
    app.include_router(health.router)
    return app


app = create_app()
```

- [ ] **Step 7: Run the test to verify it passes**

```bash
uv run pytest tests/integration/test_health.py -v
```
Expected: PASS.

- [ ] **Step 8: Commit**

From the repo root:
```bash
git add backend/
git commit -m "feat(backend): scaffold FastAPI app with health endpoint"
```

---

## Task 2: Database setup + User model

**Files:**
- Modify: `backend/pyproject.toml` (add db deps)
- Create: `backend/docker-compose.yml`
- Create: `backend/.env.example`
- Create: `backend/src/butter/config.py`
- Create: `backend/src/butter/db.py`
- Create: `backend/src/butter/models/__init__.py`
- Create: `backend/src/butter/models/base.py`
- Create: `backend/src/butter/models/user.py`
- Create: `backend/alembic.ini`
- Create: `backend/alembic/env.py`
- Create: `backend/alembic/script.py.mako`
- Create: `backend/alembic/versions/.gitkeep`
- Create: `backend/tests/integration/test_user_model.py`

- [ ] **Step 1: Add database dependencies**

Append to the `dependencies` array in `backend/pyproject.toml`:
```toml
    "sqlalchemy[asyncio]>=2.0.36",
    "asyncpg>=0.30",
    "alembic>=1.14",
    "psycopg2-binary>=2.9",
```

And to `dev`:
```toml
    "aiosqlite>=0.20",
```

Reinstall:
```bash
uv pip install -e ".[dev]"
```

- [ ] **Step 2: Add docker-compose for local Postgres**

`backend/docker-compose.yml`:
```yaml
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_USER: butter
      POSTGRES_PASSWORD: butter
      POSTGRES_DB: butter
    ports:
      - "5432:5432"
    volumes:
      - butter_pgdata:/var/lib/postgresql/data
volumes:
  butter_pgdata: {}
```

Start it:
```bash
docker compose -f backend/docker-compose.yml up -d
```
Expected: `db` container running on `localhost:5432`.

- [ ] **Step 3: Write `.env.example` and config module**

`backend/.env.example`:
```
DATABASE_URL=postgresql+asyncpg://butter:butter@localhost:5432/butter
ALEMBIC_DATABASE_URL=postgresql+psycopg2://butter:butter@localhost:5432/butter
TEST_DATABASE_URL=sqlite+aiosqlite:///:memory:
CLERK_JWKS_URL=https://example.clerk.accounts.dev/.well-known/jwks.json
CLERK_AUDIENCE=butter
ANTHROPIC_API_KEY=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_ENDPOINT_URL=
R2_BUCKET=butter-artifacts
```

`backend/src/butter/config.py`:
```python
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(..., alias="DATABASE_URL")
    test_database_url: str = Field(
        "sqlite+aiosqlite:///:memory:", alias="TEST_DATABASE_URL"
    )
    clerk_jwks_url: str = Field("", alias="CLERK_JWKS_URL")
    clerk_audience: str = Field("butter", alias="CLERK_AUDIENCE")
    anthropic_api_key: str = Field("", alias="ANTHROPIC_API_KEY")
    r2_access_key_id: str = Field("", alias="R2_ACCESS_KEY_ID")
    r2_secret_access_key: str = Field("", alias="R2_SECRET_ACCESS_KEY")
    r2_endpoint_url: str = Field("", alias="R2_ENDPOINT_URL")
    r2_bucket: str = Field("butter-artifacts", alias="R2_BUCKET")

    testing: bool = False


def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
```

- [ ] **Step 4: Write the failing test**

`backend/tests/integration/test_user_model.py`:
```python
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from butter.models.user import User


@pytest.mark.asyncio
async def test_user_can_be_persisted(db_session: AsyncSession):
    user = User(clerk_user_id="user_abc", email="agent@example.com")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    assert user.id is not None
    assert user.created_at is not None
    assert user.clerk_user_id == "user_abc"
```

`backend/tests/conftest.py` (replace earlier stub):
```python
import asyncio
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from butter.models.base import Base


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def db_engine():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncIterator[AsyncSession]:
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        yield session
```

- [ ] **Step 5: Run the test to verify it fails**

```bash
uv run pytest tests/integration/test_user_model.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'butter.models.user'`.

- [ ] **Step 6: Implement the models**

`backend/src/butter/models/__init__.py`:
```python
from butter.models.base import Base
from butter.models.user import User

__all__ = ["Base", "User"]
```

`backend/src/butter/models/base.py`:
```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    id: Mapped[str] = mapped_column(primary_key=True, default=_new_uuid)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
```

`backend/src/butter/models/user.py`:
```python
from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from butter.models.base import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("clerk_user_id"),)

    clerk_user_id: Mapped[str] = mapped_column(String(255), index=True)
    email: Mapped[str] = mapped_column(String(320))
```

`backend/src/butter/db.py`:
```python
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from butter.config import get_settings


def make_engine(url: str | None = None):
    settings = get_settings()
    return create_async_engine(url or settings.database_url, future=True)


def make_sessionmaker(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
```

- [ ] **Step 7: Run the test to verify it passes**

```bash
uv run pytest tests/integration/test_user_model.py -v
```
Expected: PASS.

- [ ] **Step 8: Initialize Alembic**

From `backend/`:
```bash
uv run alembic init -t async alembic
```
Expected: `alembic/` directory and `alembic.ini` created.

Then replace `alembic/env.py` with:
```python
import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from butter.config import get_settings
from butter.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

Generate the initial migration:
```bash
uv run alembic revision --autogenerate -m "create users table"
uv run alembic upgrade head
```
Expected: a versions file is generated; `users` table exists in local Postgres.

- [ ] **Step 9: Commit**

```bash
git add backend/
git commit -m "feat(backend): postgres setup, base model, User model, alembic"
```

---

## Task 3: Clerk JWT authentication dependency

**Files:**
- Modify: `backend/pyproject.toml` (add PyJWT, cryptography, httpx)
- Create: `backend/src/butter/auth.py`
- Create: `backend/tests/integration/test_auth.py`

- [ ] **Step 1: Add auth dependencies**

Append to `dependencies` in `pyproject.toml`:
```toml
    "pyjwt[crypto]>=2.9",
    "httpx>=0.28",
```

Reinstall:
```bash
uv pip install -e ".[dev]"
```

- [ ] **Step 2: Write the failing test**

`backend/tests/integration/test_auth.py`:
```python
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from butter.auth import ClerkAuth, ClerkUser


def _make_keypair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, private.public_key()


@pytest.mark.asyncio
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


@pytest.mark.asyncio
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
```

- [ ] **Step 3: Run test to verify it fails**

```bash
uv run pytest tests/integration/test_auth.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'butter.auth'`.

- [ ] **Step 4: Implement ClerkAuth**

`backend/src/butter/auth.py`:
```python
from dataclasses import dataclass
from typing import Callable

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from fastapi import Depends, Header, HTTPException, status
from jwt import PyJWKClient

from butter.config import get_settings


@dataclass(frozen=True)
class ClerkUser:
    clerk_user_id: str
    email: str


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
        return ClerkUser(
            clerk_user_id=payload["sub"],
            email=payload.get("email", ""),
        )


def _httpx_jwks_resolver(jwks_url: str) -> JwksResolver:
    client = PyJWKClient(jwks_url)

    def resolve(kid: str) -> RSAPublicKey:
        signing_key = client.get_signing_key(kid)
        return signing_key.key  # type: ignore[return-value]

    return resolve


def get_clerk_auth() -> ClerkAuth:
    settings = get_settings()
    resolver = _httpx_jwks_resolver(settings.clerk_jwks_url)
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
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
```

- [ ] **Step 5: Run test to verify it passes**

```bash
uv run pytest tests/integration/test_auth.py -v
```
Expected: PASS (both cases).

- [ ] **Step 6: Commit**

```bash
git add backend/
git commit -m "feat(backend): Clerk JWT verification dependency"
```

---

## Task 4: R2 storage client + Document model + upload endpoint

**Files:**
- Modify: `backend/pyproject.toml` (add boto3)
- Create: `backend/src/butter/storage.py`
- Create: `backend/src/butter/models/document.py`
- Modify: `backend/src/butter/models/__init__.py`
- Create: `backend/src/butter/schemas/__init__.py`
- Create: `backend/src/butter/schemas/document.py`
- Create: `backend/src/butter/routes/documents.py`
- Modify: `backend/src/butter/main.py`
- Create: `backend/tests/unit/__init__.py`
- Create: `backend/tests/unit/test_storage.py`
- Create: `backend/tests/integration/test_documents.py`

- [ ] **Step 1: Add boto3 + moto for tests**

`pyproject.toml` deps:
```toml
    "boto3>=1.35",
```

Dev deps:
```toml
    "moto[s3]>=5.0",
```

Reinstall:
```bash
uv pip install -e ".[dev]"
```

- [ ] **Step 2: Write failing storage test**

`backend/tests/unit/__init__.py`:
```python
```

`backend/tests/unit/test_storage.py`:
```python
import boto3
import pytest
from moto import mock_aws

from butter.storage import StorageClient


@pytest.fixture
def s3_bucket():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="butter-test")
        yield "butter-test"


def test_put_and_get(s3_bucket):
    storage = StorageClient(
        bucket=s3_bucket,
        endpoint_url=None,
        access_key_id="x",
        secret_access_key="y",
    )
    storage.put("docs/abc.txt", b"hello", content_type="text/plain")
    body = storage.get("docs/abc.txt")
    assert body == b"hello"


def test_presigned_url_returned(s3_bucket):
    storage = StorageClient(
        bucket=s3_bucket,
        endpoint_url=None,
        access_key_id="x",
        secret_access_key="y",
    )
    url = storage.signed_url("docs/abc.txt", expires_in=60)
    assert "docs/abc.txt" in url
    assert "Signature" in url or "X-Amz-Signature" in url
```

- [ ] **Step 3: Run to verify fail**

```bash
uv run pytest tests/unit/test_storage.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'butter.storage'`.

- [ ] **Step 4: Implement StorageClient**

`backend/src/butter/storage.py`:
```python
from dataclasses import dataclass

import boto3
from botocore.config import Config


@dataclass
class StorageClient:
    bucket: str
    endpoint_url: str | None
    access_key_id: str
    secret_access_key: str

    def _client(self):
        return boto3.client(
            "s3",
            endpoint_url=self.endpoint_url or None,
            aws_access_key_id=self.access_key_id,
            aws_secret_access_key=self.secret_access_key,
            region_name="auto",
            config=Config(signature_version="s3v4"),
        )

    def put(self, key: str, body: bytes, content_type: str) -> None:
        self._client().put_object(
            Bucket=self.bucket, Key=key, Body=body, ContentType=content_type
        )

    def get(self, key: str) -> bytes:
        resp = self._client().get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def signed_url(self, key: str, expires_in: int = 300) -> str:
        return self._client().generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )
```

- [ ] **Step 5: Run to verify pass**

```bash
uv run pytest tests/unit/test_storage.py -v
```
Expected: PASS (both cases).

- [ ] **Step 6: Write failing Document + upload endpoint test**

`backend/tests/integration/test_documents.py`:
```python
import pytest
from httpx import ASGITransport, AsyncClient

from butter.main import create_app
from butter.models.document import Document, DocumentKind


@pytest.mark.asyncio
async def test_document_can_be_persisted(db_session):
    doc = Document(
        deal_id="deal_1",
        owner_user_id="user_1",
        kind=DocumentKind.UNKNOWN,
        storage_key="docs/deal_1/abc.pdf",
        original_filename="abc.pdf",
        content_type="application/pdf",
        size_bytes=1234,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)
    assert doc.id is not None
    assert doc.kind == DocumentKind.UNKNOWN
```


- [ ] **Step 7: Run to verify fail**

```bash
uv run pytest tests/integration/test_documents.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'butter.models.document'`.

- [ ] **Step 8: Implement Document model and schemas**

`backend/src/butter/models/document.py`:
```python
from enum import StrEnum

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from butter.models.base import Base


class DocumentKind(StrEnum):
    UNKNOWN = "unknown"
    MLS_LISTING = "mls_listing"
    PRE_APPROVAL = "pre_approval"
    BUSINESS_CARD = "business_card"
    OFFER_EMAIL = "offer_email"
    ID_DOCUMENT = "id_document"
    PRIOR_CONTRACT = "prior_contract"
    OTHER = "other"


class Document(Base):
    __tablename__ = "documents"

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[DocumentKind] = mapped_column(String(32), default=DocumentKind.UNKNOWN)
    storage_key: Mapped[str] = mapped_column(String(512))
    original_filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
```

`backend/src/butter/models/__init__.py` (replace):
```python
from butter.models.base import Base
from butter.models.document import Document, DocumentKind
from butter.models.user import User

__all__ = ["Base", "User", "Document", "DocumentKind"]
```

`backend/src/butter/schemas/__init__.py`:
```python
```

`backend/src/butter/schemas/document.py`:
```python
from pydantic import BaseModel

from butter.models.document import DocumentKind


class DocumentOut(BaseModel):
    id: str
    deal_id: str
    kind: DocumentKind
    original_filename: str
    content_type: str
    size_bytes: int

    model_config = {"from_attributes": True}
```

- [ ] **Step 9: Run to verify Document test passes**

```bash
uv run pytest tests/integration/test_documents.py -v
```
Expected: PASS.

- [ ] **Step 10: Commit**

```bash
git add backend/
git commit -m "feat(backend): R2 storage client, Document model and schema"
```

Note: the HTTP upload endpoint is added in Task 12 when the intake pipeline is ready to consume it. We could add it earlier but it has no caller until then.

---

## Task 5: Deal Pydantic schema + DB model + CRUD endpoints

**Files:**
- Create: `backend/src/butter/schemas/deal.py`
- Create: `backend/src/butter/models/deal.py`
- Modify: `backend/src/butter/models/__init__.py`
- Create: `backend/src/butter/routes/deals.py`
- Modify: `backend/src/butter/main.py`
- Create: `backend/tests/integration/test_deals.py`

- [ ] **Step 1: Write failing schema test**

`backend/tests/integration/test_deals.py`:
```python
import pytest

from butter.schemas.deal import (
    Deal,
    Party,
    PartyRole,
    Property,
    Provenance,
    Terms,
    FieldProvenance,
)


def test_empty_deal_constructs():
    deal = Deal()
    assert deal.parties.buyers == []
    assert deal.property is None
    assert deal.terms is None
    assert deal.situation_flags == {}


def test_deal_with_party_and_provenance():
    deal = Deal(
        parties=Deal.Parties(
            buyers=[Party(role=PartyRole.BUYER, name="John Smith")],
        ),
        property=Property(address="123 Main St", county="Montgomery", year_built=1970),
        terms=Terms(price=650_000, financing_type="conventional"),
        situation_flags={"hoa": True, "pre_1978": True},
        provenance=Provenance(
            fields={
                "property.year_built": FieldProvenance(
                    source_doc_id="doc_1",
                    extracted_value=1970,
                    confidence=0.92,
                )
            }
        ),
    )
    assert deal.property.year_built == 1970
    assert deal.situation_flags["pre_1978"] is True
    assert deal.provenance.fields["property.year_built"].confidence == 0.92
```

- [ ] **Step 2: Run to verify fail**

```bash
uv run pytest tests/integration/test_deals.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'butter.schemas.deal'`.

- [ ] **Step 3: Implement Deal schemas**

`backend/src/butter/schemas/deal.py`:
```python
from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class PartyRole(StrEnum):
    BUYER = "buyer"
    SELLER = "seller"
    BUYER_AGENT = "buyer_agent"
    LISTING_AGENT = "listing_agent"
    LENDER = "lender"


class Party(BaseModel):
    role: PartyRole
    name: str
    email: str | None = None
    phone: str | None = None
    company: str | None = None


class Property(BaseModel):
    address: str | None = None
    county: str | None = None
    mls_id: str | None = None
    apn: str | None = None
    type: str | None = None  # SFR, condo, townhome
    year_built: int | None = None
    hoa_name: str | None = None
    condo_name: str | None = None


class Contingencies(BaseModel):
    inspection_days: int | None = None
    financing_days: int | None = None
    appraisal_days: int | None = None
    home_sale_days: int | None = None


class Terms(BaseModel):
    price: int | None = None
    emd_amount: int | None = None
    emd_deadline: date | None = None
    close_date: date | None = None
    financing_type: str | None = None  # cash, conventional, fha, va
    down_payment: int | None = None
    contingencies: Contingencies = Field(default_factory=Contingencies)
    inclusions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)


class FieldProvenance(BaseModel):
    source_doc_id: str | None = None
    extracted_value: Any = None
    confidence: float = 0.0
    agent_override: bool = False
    conflicts: list[dict[str, Any]] = Field(default_factory=list)


class Provenance(BaseModel):
    fields: dict[str, FieldProvenance] = Field(default_factory=dict)


class Deal(BaseModel):
    class Parties(BaseModel):
        buyers: list[Party] = Field(default_factory=list)
        sellers: list[Party] = Field(default_factory=list)
        buyer_agent: Party | None = None
        listing_agent: Party | None = None
        lender: Party | None = None

    parties: Parties = Field(default_factory=Parties)
    property: Property | None = None
    terms: Terms | None = None
    situation_flags: dict[str, bool] = Field(default_factory=dict)
    provenance: Provenance = Field(default_factory=Provenance)


class DealFacts(BaseModel):
    """A *partial* extraction from one source document. All fields optional."""

    parties: Deal.Parties = Field(default_factory=Deal.Parties)
    property: Property | None = None
    terms: Terms | None = None
    situation_flags: dict[str, bool] = Field(default_factory=dict)
    confidences: dict[str, float] = Field(default_factory=dict)
```

- [ ] **Step 4: Run to verify schema tests pass**

```bash
uv run pytest tests/integration/test_deals.py -v
```
Expected: both PASS.

- [ ] **Step 5: Add Deal DB model**

`backend/src/butter/models/deal.py`:
```python
from sqlalchemy import JSON, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from butter.models.base import Base


class JSONorJSONB(TypeDecorator):
    """JSONB in Postgres, plain JSON in SQLite (for tests)."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):  # type: ignore[override]
        if dialect.name == "postgresql":
            return dialect.type_descriptor(JSONB())
        return dialect.type_descriptor(JSON())


class Deal(Base):
    __tablename__ = "deals"

    owner_user_id: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[dict] = mapped_column(JSONorJSONB, default=dict)
```

Update `backend/src/butter/models/__init__.py`:
```python
from butter.models.base import Base
from butter.models.deal import Deal as DealRow
from butter.models.document import Document, DocumentKind
from butter.models.user import User

__all__ = ["Base", "User", "Document", "DocumentKind", "DealRow"]
```

- [ ] **Step 6: Write failing CRUD test**

Append to `backend/tests/integration/test_deals.py`:
```python
import pytest
from httpx import ASGITransport, AsyncClient

from butter.main import create_app
from butter.auth import ClerkUser, require_user


def _override_user(app):
    app.dependency_overrides[require_user] = lambda: ClerkUser(
        clerk_user_id="user_1", email="agent@example.com"
    )


@pytest.mark.asyncio
async def test_create_and_get_deal(db_session, db_engine, monkeypatch):
    from butter.routes import deals as deals_route
    from butter.db import make_sessionmaker

    factory = make_sessionmaker(db_engine)
    monkeypatch.setattr(deals_route, "session_factory", factory)

    app = create_app()
    _override_user(app)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post("/deals", json={})
        assert create.status_code == 201
        deal_id = create.json()["id"]

        get = await client.get(f"/deals/{deal_id}")
        assert get.status_code == 200
        body = get.json()
        assert body["id"] == deal_id
        assert body["deal"]["parties"]["buyers"] == []
```

- [ ] **Step 7: Run to verify fail**

```bash
uv run pytest tests/integration/test_deals.py::test_create_and_get_deal -v
```
Expected: FAIL — missing route module.

- [ ] **Step 8: Implement deals route**

`backend/src/butter/routes/deals.py`:
```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from butter.auth import ClerkUser, require_user
from butter.db import make_engine, make_sessionmaker
from butter.models import DealRow
from butter.schemas.deal import Deal

router = APIRouter(prefix="/deals", tags=["deals"])

# Module-level sessionmaker; tests monkeypatch this.
session_factory: async_sessionmaker[AsyncSession] = make_sessionmaker(make_engine())


async def _session() -> AsyncSession:
    async with session_factory() as session:
        yield session


@router.post("", status_code=201)
async def create_deal(user: ClerkUser = Depends(require_user)) -> dict:
    async with session_factory() as session:
        row = DealRow(owner_user_id=user.clerk_user_id, payload=Deal().model_dump(mode="json"))
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return {"id": row.id}


@router.get("/{deal_id}")
async def get_deal(deal_id: str, user: ClerkUser = Depends(require_user)) -> dict:
    async with session_factory() as session:
        row = await session.get(DealRow, deal_id)
        if row is None or row.owner_user_id != user.clerk_user_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        return {"id": row.id, "deal": row.payload}
```

Modify `backend/src/butter/main.py`:
```python
from fastapi import FastAPI

from butter.routes import deals, health


def create_app() -> FastAPI:
    app = FastAPI(title="butter", version="0.1.0")
    app.include_router(health.router)
    app.include_router(deals.router)
    return app


app = create_app()
```

- [ ] **Step 9: Run to verify pass**

```bash
uv run pytest tests/integration/test_deals.py -v
```
Expected: all PASS.

- [ ] **Step 10: Generate migration and commit**

```bash
uv run alembic revision --autogenerate -m "add deals and documents tables"
uv run alembic upgrade head
git add backend/
git commit -m "feat(backend): Deal schema, DB model, and CRUD endpoints"
```

---

## Task 6: Anthropic client wrapper with prompt caching

**Files:**
- Modify: `backend/pyproject.toml` (add anthropic)
- Create: `backend/src/butter/llm/__init__.py`
- Create: `backend/src/butter/llm/client.py`
- Create: `backend/src/butter/llm/prompts.py`
- Create: `backend/tests/unit/test_llm_client.py`
- Create: `backend/tests/fixtures/__init__.py`
- Create: `backend/tests/fixtures/responses/__init__.py`
- Create: `backend/tests/fixtures/responses/classifier_pre_approval.json`

- [ ] **Step 1: Add anthropic dep**

`pyproject.toml`:
```toml
    "anthropic>=0.39",
```

Reinstall:
```bash
uv pip install -e ".[dev]"
```

- [ ] **Step 2: Write the failing test**

`backend/tests/fixtures/__init__.py`:
```python
```

`backend/tests/fixtures/responses/__init__.py`:
```python
```

`backend/tests/fixtures/responses/classifier_pre_approval.json`:
```json
{
  "id": "msg_test_1",
  "type": "message",
  "role": "assistant",
  "model": "claude-sonnet-4-6",
  "content": [
    {
      "type": "tool_use",
      "id": "tu_1",
      "name": "classify_document",
      "input": { "kind": "pre_approval", "confidence": 0.97 }
    }
  ],
  "stop_reason": "tool_use",
  "usage": { "input_tokens": 1200, "output_tokens": 30, "cache_read_input_tokens": 1100 }
}
```

`backend/tests/unit/test_llm_client.py`:
```python
import json
from pathlib import Path

import pytest

from butter.llm.client import LLMClient, ToolCall


class _FakeAnthropic:
    def __init__(self, response):
        self._response = response
        self.last_payload = None

    class _Messages:
        def __init__(self, parent):
            self._parent = parent

        def create(self, **kwargs):
            self._parent.last_payload = kwargs
            return self._parent._response

    @property
    def messages(self):
        return self._Messages(self)


@pytest.mark.asyncio
async def test_tool_call_extraction_from_response():
    raw = json.loads(
        Path("tests/fixtures/responses/classifier_pre_approval.json").read_text()
    )
    fake_response = type("Resp", (), {})()
    fake_response.content = [
        type("Block", (), {"type": "tool_use", "name": b["name"], "input": b["input"]})()
        for b in raw["content"]
    ]
    fake_response.usage = type("U", (), raw["usage"])()

    client = LLMClient(api_key="test", _anthropic=_FakeAnthropic(fake_response))
    result = await client.call_with_tool(
        system="You are a classifier.",
        user_content=[{"type": "text", "text": "Sample doc"}],
        tool={"name": "classify_document", "description": "", "input_schema": {}},
        cache_system=True,
    )
    assert isinstance(result, ToolCall)
    assert result.name == "classify_document"
    assert result.input == {"kind": "pre_approval", "confidence": 0.97}


@pytest.mark.asyncio
async def test_system_prompt_is_marked_for_caching():
    raw = json.loads(
        Path("tests/fixtures/responses/classifier_pre_approval.json").read_text()
    )
    fake_response = type("Resp", (), {})()
    fake_response.content = [
        type("Block", (), {"type": "tool_use", "name": b["name"], "input": b["input"]})()
        for b in raw["content"]
    ]
    fake_response.usage = type("U", (), raw["usage"])()

    fake = _FakeAnthropic(fake_response)
    client = LLMClient(api_key="test", _anthropic=fake)
    await client.call_with_tool(
        system="big cached system prompt",
        user_content=[{"type": "text", "text": "x"}],
        tool={"name": "t", "description": "", "input_schema": {}},
        cache_system=True,
    )

    sys_field = fake.last_payload["system"]
    assert isinstance(sys_field, list)
    assert sys_field[0]["cache_control"] == {"type": "ephemeral"}
```

- [ ] **Step 3: Run to verify fail**

```bash
uv run pytest tests/unit/test_llm_client.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'butter.llm.client'`.

- [ ] **Step 4: Implement LLMClient**

`backend/src/butter/llm/__init__.py`:
```python
```

`backend/src/butter/llm/client.py`:
```python
from dataclasses import dataclass
from typing import Any

import anthropic

DEFAULT_MODEL = "claude-sonnet-4-6"


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: dict[str, Any]


class LLMClient:
    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        _anthropic: Any | None = None,
    ) -> None:
        self._model = model
        self._client = _anthropic or anthropic.Anthropic(api_key=api_key)

    async def call_with_tool(
        self,
        *,
        system: str,
        user_content: list[dict[str, Any]],
        tool: dict[str, Any],
        cache_system: bool = True,
        max_tokens: int = 2048,
    ) -> ToolCall:
        system_field: Any
        if cache_system:
            system_field = [
                {
                    "type": "text",
                    "text": system,
                    "cache_control": {"type": "ephemeral"},
                }
            ]
        else:
            system_field = system

        response = self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            system=system_field,
            tools=[tool],
            tool_choice={"type": "tool", "name": tool["name"]},
            messages=[{"role": "user", "content": user_content}],
        )

        for block in response.content:
            if getattr(block, "type", None) == "tool_use":
                return ToolCall(name=block.name, input=dict(block.input))
        raise RuntimeError("model returned no tool_use block")
```

`backend/src/butter/llm/prompts.py`:
```python
DEAL_SCHEMA_PRIMER = """
You extract structured residential real estate deal facts from a single source
document (which may be text, a PDF, or an image of one of: MLS listing, lender
pre-approval, business card, email, prior contract, ID document).

The deal schema:
- parties: buyers[], sellers[], buyer_agent, listing_agent, lender. Each party
  has: role, name, email, phone, company.
- property: address, county, mls_id, apn, type (SFR/condo/townhome), year_built,
  hoa_name, condo_name.
- terms: price (USD int), emd_amount, emd_deadline (YYYY-MM-DD), close_date,
  financing_type (cash/conventional/fha/va), down_payment,
  contingencies{inspection_days, financing_days, appraisal_days, home_sale_days},
  inclusions[], exclusions[].
- situation_flags: booleans you set when evident (hoa, condo, pre_1978, septic,
  well, reo, short_sale, mont_county_iz, gcaar_region).
- confidences: a map of dotted paths to 0.0-1.0 confidence per field you set.

Rules:
1. Set ONLY fields the document evidences. Leave others null/empty.
2. Do not guess. If you cannot read a value, omit it.
3. The state is Maryland; counties are MD counties.
4. Year_built triggers pre_1978 automatically when known < 1978.
5. county in {Montgomery, Prince Georges, Washington DC} triggers gcaar_region.
""".strip()


CLASSIFIER_PROMPT = """
You classify a single uploaded document into one of: mls_listing, pre_approval,
business_card, offer_email, id_document, prior_contract, other. Provide a
confidence 0.0-1.0.
""".strip()
```

- [ ] **Step 5: Run to verify pass**

```bash
uv run pytest tests/unit/test_llm_client.py -v
```
Expected: both PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/
git commit -m "feat(backend): Anthropic client wrapper with prompt caching"
```

---

## Task 7: Document classifier

**Files:**
- Create: `backend/src/butter/intake/__init__.py`
- Create: `backend/src/butter/intake/classifier.py`
- Create: `backend/tests/unit/test_classifier.py`

- [ ] **Step 1: Write failing test**

`backend/tests/unit/test_classifier.py`:
```python
import pytest

from butter.intake.classifier import DocumentClassifier
from butter.llm.client import ToolCall
from butter.models.document import DocumentKind


class _FakeLLM:
    def __init__(self, tool_call: ToolCall):
        self._tool_call = tool_call
        self.last_kwargs = None

    async def call_with_tool(self, **kwargs):
        self.last_kwargs = kwargs
        return self._tool_call


@pytest.mark.asyncio
async def test_classifies_pre_approval():
    llm = _FakeLLM(
        ToolCall(name="classify_document", input={"kind": "pre_approval", "confidence": 0.97})
    )
    classifier = DocumentClassifier(llm=llm)
    result = await classifier.classify(
        content_blocks=[{"type": "text", "text": "Loan pre-approval letter ..."}]
    )
    assert result.kind == DocumentKind.PRE_APPROVAL
    assert result.confidence == 0.97
    # Verify caching is enabled
    assert llm.last_kwargs["cache_system"] is True


@pytest.mark.asyncio
async def test_unknown_kind_falls_back_to_unknown():
    llm = _FakeLLM(
        ToolCall(name="classify_document", input={"kind": "alien_artifact", "confidence": 0.4})
    )
    classifier = DocumentClassifier(llm=llm)
    result = await classifier.classify(content_blocks=[{"type": "text", "text": "?"}])
    assert result.kind == DocumentKind.UNKNOWN
```

- [ ] **Step 2: Run to verify fail**

```bash
uv run pytest tests/unit/test_classifier.py -v
```
Expected: FAIL — missing module.

- [ ] **Step 3: Implement classifier**

`backend/src/butter/intake/__init__.py`:
```python
```

`backend/src/butter/intake/classifier.py`:
```python
from dataclasses import dataclass

from butter.llm.client import LLMClient
from butter.llm.prompts import CLASSIFIER_PROMPT
from butter.models.document import DocumentKind

_TOOL = {
    "name": "classify_document",
    "description": "Classify the uploaded document.",
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {
                "type": "string",
                "enum": [k.value for k in DocumentKind if k != DocumentKind.UNKNOWN],
            },
            "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        },
        "required": ["kind", "confidence"],
    },
}


@dataclass(frozen=True)
class ClassificationResult:
    kind: DocumentKind
    confidence: float


class DocumentClassifier:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    async def classify(self, content_blocks: list[dict]) -> ClassificationResult:
        call = await self._llm.call_with_tool(
            system=CLASSIFIER_PROMPT,
            user_content=content_blocks,
            tool=_TOOL,
            cache_system=True,
        )
        kind_str = call.input.get("kind", "")
        try:
            kind = DocumentKind(kind_str)
        except ValueError:
            kind = DocumentKind.UNKNOWN
        return ClassificationResult(
            kind=kind, confidence=float(call.input.get("confidence", 0.0))
        )
```

- [ ] **Step 4: Run to verify pass**

```bash
uv run pytest tests/unit/test_classifier.py -v
```
Expected: both PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/
git commit -m "feat(backend): document classifier using Claude tool use"
```

---

## Task 8: DealFacts extractor

**Files:**
- Create: `backend/src/butter/intake/extractor.py`
- Create: `backend/tests/unit/test_extractor.py`
- Create: `backend/tests/fixtures/responses/extract_pre_approval.json`

- [ ] **Step 1: Add fixture response**

`backend/tests/fixtures/responses/extract_pre_approval.json`:
```json
{
  "parties": {
    "buyers": [{ "role": "buyer", "name": "Jane Doe", "email": "jane@ex.com" }],
    "lender": { "role": "lender", "name": "Acme Mortgage", "company": "Acme Mortgage Inc" }
  },
  "property": null,
  "terms": { "price": null, "down_payment": 130000, "financing_type": "conventional" },
  "situation_flags": {},
  "confidences": {
    "parties.buyers[0].name": 0.95,
    "parties.lender.name": 0.97,
    "terms.financing_type": 0.9,
    "terms.down_payment": 0.85
  }
}
```

- [ ] **Step 2: Write failing test**

`backend/tests/unit/test_extractor.py`:
```python
import json
from pathlib import Path

import pytest

from butter.intake.extractor import DealFactsExtractor
from butter.llm.client import ToolCall
from butter.models.document import DocumentKind


class _FakeLLM:
    def __init__(self, tool_call: ToolCall):
        self._tool_call = tool_call

    async def call_with_tool(self, **kwargs):
        return self._tool_call


@pytest.mark.asyncio
async def test_extracts_partial_dealfacts_from_pre_approval():
    payload = json.loads(
        Path("tests/fixtures/responses/extract_pre_approval.json").read_text()
    )
    llm = _FakeLLM(ToolCall(name="extract_deal_facts", input=payload))
    extractor = DealFactsExtractor(llm=llm)

    facts = await extractor.extract(
        kind=DocumentKind.PRE_APPROVAL,
        content_blocks=[{"type": "text", "text": "Acme Mortgage pre-approval ..."}],
    )

    assert facts.parties.buyers[0].name == "Jane Doe"
    assert facts.parties.lender.name == "Acme Mortgage"
    assert facts.terms.down_payment == 130_000
    assert facts.terms.financing_type == "conventional"
    assert facts.confidences["parties.lender.name"] == 0.97
```

- [ ] **Step 3: Run to verify fail**

```bash
uv run pytest tests/unit/test_extractor.py -v
```
Expected: FAIL — missing module.

- [ ] **Step 4: Implement extractor**

`backend/src/butter/intake/extractor.py`:
```python
from butter.llm.client import LLMClient
from butter.llm.prompts import DEAL_SCHEMA_PRIMER
from butter.models.document import DocumentKind
from butter.schemas.deal import DealFacts

_TOOL = {
    "name": "extract_deal_facts",
    "description": "Extract a partial DealFacts record from one document.",
    "input_schema": {
        "type": "object",
        "additionalProperties": True,
        "properties": {
            "parties": {"type": "object"},
            "property": {"type": ["object", "null"]},
            "terms": {"type": ["object", "null"]},
            "situation_flags": {"type": "object"},
            "confidences": {"type": "object"},
        },
    },
}


class DealFactsExtractor:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    async def extract(
        self,
        kind: DocumentKind,
        content_blocks: list[dict],
    ) -> DealFacts:
        system = (
            DEAL_SCHEMA_PRIMER
            + f"\n\nThe document type is: {kind.value}.\n"
            + "Return only fields evidenced by the document. Use the tool."
        )
        call = await self._llm.call_with_tool(
            system=system,
            user_content=content_blocks,
            tool=_TOOL,
            cache_system=True,
            max_tokens=2048,
        )
        return DealFacts.model_validate(call.input)
```

- [ ] **Step 5: Run to verify pass**

```bash
uv run pytest tests/unit/test_extractor.py -v
```
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/
git commit -m "feat(backend): DealFacts extractor using Claude tool use"
```

---

## Task 9: Parallel extraction orchestrator

**Files:**
- Create: `backend/src/butter/intake/orchestrator.py`
- Create: `backend/tests/unit/test_orchestrator.py`

- [ ] **Step 1: Write failing test**

`backend/tests/unit/test_orchestrator.py`:
```python
import asyncio

import pytest

from butter.intake.orchestrator import ExtractionInput, IntakeOrchestrator
from butter.models.document import DocumentKind
from butter.schemas.deal import DealFacts, Party, PartyRole, Property, Terms


class _FakeClassifier:
    def __init__(self, kinds: dict[str, DocumentKind]):
        self._kinds = kinds
        self.classify_calls = 0

    async def classify(self, content_blocks):
        self.classify_calls += 1
        text = content_blocks[0]["text"]
        kind = self._kinds.get(text, DocumentKind.UNKNOWN)
        return type("R", (), {"kind": kind, "confidence": 0.9})()


class _FakeExtractor:
    def __init__(self, results: dict[DocumentKind, DealFacts]):
        self._results = results
        self.extract_calls = 0
        self._lock = asyncio.Lock()

    async def extract(self, kind, content_blocks):
        async with self._lock:
            self.extract_calls += 1
        await asyncio.sleep(0.01)
        return self._results[kind]


@pytest.mark.asyncio
async def test_orchestrator_classifies_and_extracts_in_parallel():
    classifier = _FakeClassifier(
        kinds={
            "MLS listing": DocumentKind.MLS_LISTING,
            "Pre-approval": DocumentKind.PRE_APPROVAL,
        }
    )
    facts_a = DealFacts(
        parties=DealFacts.model_fields["parties"].default_factory(),
        property=Property(address="123 Main St", county="Montgomery"),
    )
    facts_b = DealFacts(
        parties=DealFacts.model_fields["parties"].default_factory(),
        terms=Terms(down_payment=130_000),
    )
    extractor = _FakeExtractor({DocumentKind.MLS_LISTING: facts_a, DocumentKind.PRE_APPROVAL: facts_b})

    orchestrator = IntakeOrchestrator(classifier=classifier, extractor=extractor)
    results = await orchestrator.run(
        inputs=[
            ExtractionInput(doc_id="doc_a", content_blocks=[{"type": "text", "text": "MLS listing"}]),
            ExtractionInput(doc_id="doc_b", content_blocks=[{"type": "text", "text": "Pre-approval"}]),
        ]
    )

    assert len(results) == 2
    by_id = {r.doc_id: r for r in results}
    assert by_id["doc_a"].kind == DocumentKind.MLS_LISTING
    assert by_id["doc_a"].facts.property.address == "123 Main St"
    assert by_id["doc_b"].facts.terms.down_payment == 130_000
    assert classifier.classify_calls == 2
    assert extractor.extract_calls == 2
```

- [ ] **Step 2: Run to verify fail**

```bash
uv run pytest tests/unit/test_orchestrator.py -v
```
Expected: FAIL — missing module.

- [ ] **Step 3: Implement orchestrator**

`backend/src/butter/intake/orchestrator.py`:
```python
import asyncio
from dataclasses import dataclass

from butter.intake.classifier import DocumentClassifier
from butter.intake.extractor import DealFactsExtractor
from butter.models.document import DocumentKind
from butter.schemas.deal import DealFacts


@dataclass(frozen=True)
class ExtractionInput:
    doc_id: str
    content_blocks: list[dict]


@dataclass(frozen=True)
class ExtractionResult:
    doc_id: str
    kind: DocumentKind
    facts: DealFacts


class IntakeOrchestrator:
    def __init__(
        self,
        classifier: DocumentClassifier,
        extractor: DealFactsExtractor,
    ) -> None:
        self._classifier = classifier
        self._extractor = extractor

    async def _one(self, item: ExtractionInput) -> ExtractionResult:
        cls = await self._classifier.classify(item.content_blocks)
        facts = await self._extractor.extract(kind=cls.kind, content_blocks=item.content_blocks)
        return ExtractionResult(doc_id=item.doc_id, kind=cls.kind, facts=facts)

    async def run(self, inputs: list[ExtractionInput]) -> list[ExtractionResult]:
        return await asyncio.gather(*(self._one(i) for i in inputs))
```

- [ ] **Step 4: Run to verify pass**

```bash
uv run pytest tests/unit/test_orchestrator.py -v
```
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/
git commit -m "feat(backend): parallel intake orchestrator"
```

---

## Task 10: Deterministic merger + conflict detection

**Files:**
- Create: `backend/src/butter/intake/merger.py`
- Create: `backend/tests/unit/test_merger.py`

- [ ] **Step 1: Write failing tests**

`backend/tests/unit/test_merger.py`:
```python
from butter.intake.merger import merge_partials
from butter.intake.orchestrator import ExtractionResult
from butter.models.document import DocumentKind
from butter.schemas.deal import (
    DealFacts,
    Party,
    PartyRole,
    Property,
    Terms,
)


def _facts(
    *,
    buyer: str | None = None,
    address: str | None = None,
    price: int | None = None,
    year_built: int | None = None,
    confidences: dict[str, float] | None = None,
) -> DealFacts:
    facts = DealFacts()
    if buyer is not None:
        facts.parties.buyers = [Party(role=PartyRole.BUYER, name=buyer)]
    if address is not None:
        facts.property = Property(address=address)
    if price is not None:
        facts.terms = Terms(price=price)
    if year_built is not None:
        prop = facts.property or Property()
        prop.year_built = year_built
        facts.property = prop
    facts.confidences = confidences or {}
    return facts


def test_merge_non_conflicting_partials():
    r1 = ExtractionResult(doc_id="doc_a", kind=DocumentKind.MLS_LISTING, facts=_facts(address="123 Main St"))
    r2 = ExtractionResult(doc_id="doc_b", kind=DocumentKind.PRE_APPROVAL, facts=_facts(buyer="Jane Doe", price=650_000))

    deal = merge_partials([r1, r2])

    assert deal.property.address == "123 Main St"
    assert deal.parties.buyers[0].name == "Jane Doe"
    assert deal.terms.price == 650_000
    assert deal.provenance.fields["property.address"].source_doc_id == "doc_a"
    assert deal.provenance.fields["terms.price"].source_doc_id == "doc_b"


def test_merge_conflict_surfaces_both_values():
    r1 = ExtractionResult(doc_id="doc_a", kind=DocumentKind.MLS_LISTING, facts=_facts(price=650_000))
    r2 = ExtractionResult(doc_id="doc_b", kind=DocumentKind.OFFER_EMAIL, facts=_facts(price=655_000))

    deal = merge_partials([r1, r2])

    prov = deal.provenance.fields["terms.price"]
    assert deal.terms.price is None  # unresolved
    assert len(prov.conflicts) == 2
    sources = {c["source_doc_id"]: c["value"] for c in prov.conflicts}
    assert sources == {"doc_a": 650_000, "doc_b": 655_000}


def test_year_built_under_1978_sets_pre_1978_flag():
    r1 = ExtractionResult(doc_id="doc_a", kind=DocumentKind.MLS_LISTING, facts=_facts(year_built=1972))
    deal = merge_partials([r1])
    assert deal.situation_flags["pre_1978"] is True


def test_higher_confidence_wins_when_equal_value_repeated():
    r1 = ExtractionResult(
        doc_id="doc_a",
        kind=DocumentKind.MLS_LISTING,
        facts=_facts(address="123 Main St", confidences={"property.address": 0.7}),
    )
    r2 = ExtractionResult(
        doc_id="doc_b",
        kind=DocumentKind.PRIOR_CONTRACT,
        facts=_facts(address="123 Main St", confidences={"property.address": 0.95}),
    )
    deal = merge_partials([r1, r2])
    assert deal.provenance.fields["property.address"].source_doc_id == "doc_b"
    assert deal.provenance.fields["property.address"].confidence == 0.95
```

- [ ] **Step 2: Run to verify fail**

```bash
uv run pytest tests/unit/test_merger.py -v
```
Expected: FAIL — missing module.

- [ ] **Step 3: Implement merger**

`backend/src/butter/intake/merger.py`:
```python
from typing import Any

from butter.intake.orchestrator import ExtractionResult
from butter.schemas.deal import (
    Contingencies,
    Deal,
    DealFacts,
    FieldProvenance,
    Party,
    PartyRole,
    Property,
    Provenance,
    Terms,
)


_LEAF_PATHS_PROPERTY = ("address", "county", "mls_id", "apn", "type", "year_built", "hoa_name", "condo_name")
_LEAF_PATHS_TERMS = (
    "price",
    "emd_amount",
    "emd_deadline",
    "close_date",
    "financing_type",
    "down_payment",
)


def _emit_property_facts(result: ExtractionResult) -> list[tuple[str, Any]]:
    prop = result.facts.property
    if prop is None:
        return []
    out: list[tuple[str, Any]] = []
    for field in _LEAF_PATHS_PROPERTY:
        v = getattr(prop, field, None)
        if v is not None:
            out.append((f"property.{field}", v))
    return out


def _emit_terms_facts(result: ExtractionResult) -> list[tuple[str, Any]]:
    terms = result.facts.terms
    if terms is None:
        return []
    out: list[tuple[str, Any]] = []
    for field in _LEAF_PATHS_TERMS:
        v = getattr(terms, field)
        if v is not None:
            out.append((f"terms.{field}", v))
    for field in ("inspection_days", "financing_days", "appraisal_days", "home_sale_days"):
        v = getattr(terms.contingencies, field)
        if v is not None:
            out.append((f"terms.contingencies.{field}", v))
    return out


def _emit_party_facts(result: ExtractionResult) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    parties = result.facts.parties
    for idx, buyer in enumerate(parties.buyers):
        out.append((f"parties.buyers[{idx}]", buyer))
    for idx, seller in enumerate(parties.sellers):
        out.append((f"parties.sellers[{idx}]", seller))
    for role_attr in ("buyer_agent", "listing_agent", "lender"):
        p = getattr(parties, role_attr)
        if p is not None:
            out.append((f"parties.{role_attr}", p))
    return out


def _resolve(
    observations: list[tuple[str, Any, str, float]],
) -> tuple[Any, str, float, list[dict]]:
    """observations: list of (path, value, doc_id, confidence). Returns
    (winning_value_or_None, winning_doc_id_or_'', winning_confidence,
    conflicts_list)."""
    if not observations:
        return None, "", 0.0, []

    distinct_values = {repr(v): (v, doc, conf) for _, v, doc, conf in observations}
    if len(distinct_values) == 1:
        # All sources agree — pick highest-confidence source as provenance.
        best = max(observations, key=lambda o: o[3])
        return best[1], best[2], best[3], []

    # Conflict — do not pick a winner.
    conflicts = [
        {"source_doc_id": doc, "value": v, "confidence": conf}
        for _, v, doc, conf in observations
    ]
    return None, "", 0.0, conflicts


def merge_partials(results: list[ExtractionResult]) -> Deal:
    # Bucket observations by leaf path.
    buckets: dict[str, list[tuple[str, Any, str, float]]] = {}

    def add(path: str, value: Any, doc_id: str, confidence: float) -> None:
        buckets.setdefault(path, []).append((path, value, doc_id, confidence))

    for r in results:
        confs = r.facts.confidences
        for path, value in _emit_property_facts(r) + _emit_terms_facts(r):
            add(path, value, r.doc_id, confs.get(path, 0.5))
        for path, party in _emit_party_facts(r):
            add(path, party, r.doc_id, confs.get(path + ".name", 0.5))
        for flag, value in r.facts.situation_flags.items():
            add(f"situation_flags.{flag}", value, r.doc_id, confs.get(f"situation_flags.{flag}", 0.5))

    deal = Deal()
    prov_fields: dict[str, FieldProvenance] = {}

    for path, observations in buckets.items():
        value, doc_id, conf, conflicts = _resolve(observations)
        prov_fields[path] = FieldProvenance(
            source_doc_id=doc_id or None,
            extracted_value=value,
            confidence=conf,
            conflicts=conflicts,
        )
        if value is None:
            continue
        _assign(deal, path, value)

    _derive_flags(deal)
    deal.provenance = Provenance(fields=prov_fields)
    return deal


def _assign(deal: Deal, path: str, value: Any) -> None:
    if path.startswith("property."):
        deal.property = deal.property or Property()
        setattr(deal.property, path.split(".", 1)[1], value)
    elif path.startswith("terms.contingencies."):
        deal.terms = deal.terms or Terms()
        setattr(deal.terms.contingencies, path.rsplit(".", 1)[1], value)
    elif path.startswith("terms."):
        deal.terms = deal.terms or Terms()
        setattr(deal.terms, path.split(".", 1)[1], value)
    elif path.startswith("parties.buyers["):
        if isinstance(value, Party):
            deal.parties.buyers.append(value)
    elif path.startswith("parties.sellers["):
        if isinstance(value, Party):
            deal.parties.sellers.append(value)
    elif path.startswith("parties."):
        attr = path.split(".", 1)[1]
        setattr(deal.parties, attr, value)
    elif path.startswith("situation_flags."):
        flag = path.split(".", 1)[1]
        deal.situation_flags[flag] = bool(value)


def _derive_flags(deal: Deal) -> None:
    if deal.property and deal.property.year_built is not None and deal.property.year_built < 1978:
        deal.situation_flags.setdefault("pre_1978", True)
    if deal.property and deal.property.county in {"Montgomery", "Prince Georges", "Washington DC"}:
        deal.situation_flags.setdefault("gcaar_region", True)
```

- [ ] **Step 4: Run to verify pass**

```bash
uv run pytest tests/unit/test_merger.py -v
```
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/
git commit -m "feat(backend): deterministic merger with conflict surfacing"
```

---

## Task 11: LLM tiebreaker for cosmetic variants

**Files:**
- Create: `backend/src/butter/intake/tiebreaker.py`
- Create: `backend/tests/unit/test_tiebreaker.py`

- [ ] **Step 1: Write failing test**

`backend/tests/unit/test_tiebreaker.py`:
```python
import pytest

from butter.intake.tiebreaker import CosmeticTiebreaker
from butter.llm.client import ToolCall
from butter.schemas.deal import Deal, FieldProvenance, Provenance


class _FakeLLM:
    def __init__(self, decision):
        self._decision = decision

    async def call_with_tool(self, **kwargs):
        return ToolCall(name="resolve_variant", input=self._decision)


@pytest.mark.asyncio
async def test_resolves_name_variant():
    deal = Deal()
    deal.provenance = Provenance(
        fields={
            "parties.buyers[0]": FieldProvenance(
                source_doc_id=None,
                extracted_value=None,
                confidence=0.0,
                conflicts=[
                    {"source_doc_id": "doc_a", "value": {"role": "buyer", "name": "John Smith"}, "confidence": 0.9},
                    {"source_doc_id": "doc_b", "value": {"role": "buyer", "name": "Jonathan Q. Smith"}, "confidence": 0.85},
                ],
            )
        }
    )

    llm = _FakeLLM(
        {
            "kind": "cosmetic_resolved",
            "winning_source_doc_id": "doc_b",
            "reason": "longer, fully-spelled name preferred over short form",
        }
    )

    tb = CosmeticTiebreaker(llm=llm, eligible_paths={"parties.buyers[0]"})
    resolved = await tb.resolve(deal)

    field = resolved.provenance.fields["parties.buyers[0]"]
    assert field.source_doc_id == "doc_b"
    assert field.extracted_value["name"] == "Jonathan Q. Smith"
    assert field.conflicts == []


@pytest.mark.asyncio
async def test_substantive_conflict_left_unresolved():
    deal = Deal()
    deal.provenance = Provenance(
        fields={
            "terms.price": FieldProvenance(
                source_doc_id=None,
                extracted_value=None,
                confidence=0.0,
                conflicts=[
                    {"source_doc_id": "doc_a", "value": 650_000, "confidence": 0.9},
                    {"source_doc_id": "doc_b", "value": 655_000, "confidence": 0.9},
                ],
            )
        }
    )

    llm = _FakeLLM({"kind": "substantive_unresolved", "winning_source_doc_id": None, "reason": ""})
    tb = CosmeticTiebreaker(llm=llm, eligible_paths={"terms.price"})  # path eligible but model refuses
    resolved = await tb.resolve(deal)

    field = resolved.provenance.fields["terms.price"]
    assert field.extracted_value is None
    assert len(field.conflicts) == 2
```

- [ ] **Step 2: Run to verify fail**

```bash
uv run pytest tests/unit/test_tiebreaker.py -v
```
Expected: FAIL — missing module.

- [ ] **Step 3: Implement tiebreaker**

`backend/src/butter/intake/tiebreaker.py`:
```python
from butter.llm.client import LLMClient
from butter.schemas.deal import Deal, FieldProvenance


_DEFAULT_ELIGIBLE = frozenset(
    {
        "parties.buyers[0]",
        "parties.buyers[1]",
        "parties.sellers[0]",
        "parties.sellers[1]",
        "parties.buyer_agent",
        "parties.listing_agent",
        "parties.lender",
        "property.address",
    }
)

_PROMPT = """
You resolve cosmetic differences between two extracted values for the same
field across source documents. Examples of cosmetic differences: "John" vs
"Jonathan", "123 Main St" vs "123 Main Street", "Jane Doe" vs "Mrs. Jane Doe".

Substantive differences are NEVER cosmetic. Examples of substantive:
different dollar amounts, different dates, different addresses (different
streets/cities), different emails.

If cosmetic, pick the source doc whose value should win (prefer the more
complete / formal one). If substantive or you're unsure, mark unresolved.
""".strip()


_TOOL = {
    "name": "resolve_variant",
    "description": "Decide whether a multi-source conflict is cosmetic and pick a winner if so.",
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["cosmetic_resolved", "substantive_unresolved"]},
            "winning_source_doc_id": {"type": ["string", "null"]},
            "reason": {"type": "string"},
        },
        "required": ["kind", "winning_source_doc_id", "reason"],
    },
}


class CosmeticTiebreaker:
    def __init__(self, llm: LLMClient, eligible_paths: set[str] | None = None) -> None:
        self._llm = llm
        self._eligible = frozenset(eligible_paths) if eligible_paths else _DEFAULT_ELIGIBLE

    async def resolve(self, deal: Deal) -> Deal:
        for path, prov in deal.provenance.fields.items():
            if path not in self._eligible:
                continue
            if len(prov.conflicts) < 2:
                continue
            decision = await self._llm.call_with_tool(
                system=_PROMPT,
                user_content=[
                    {
                        "type": "text",
                        "text": (
                            f"Field path: {path}\n"
                            f"Conflicts: {prov.conflicts}"
                        ),
                    }
                ],
                tool=_TOOL,
                cache_system=True,
            )
            if decision.input.get("kind") != "cosmetic_resolved":
                continue
            winner_doc = decision.input.get("winning_source_doc_id")
            winner = next(
                (c for c in prov.conflicts if c["source_doc_id"] == winner_doc), None
            )
            if not winner:
                continue
            deal.provenance.fields[path] = FieldProvenance(
                source_doc_id=winner["source_doc_id"],
                extracted_value=winner["value"],
                confidence=winner.get("confidence", 0.5),
                conflicts=[],
            )
            _apply_value(deal, path, winner["value"])
        return deal


def _apply_value(deal: Deal, path: str, value) -> None:
    # Mirror of merger._assign for the subset of paths the tiebreaker handles.
    from butter.intake.merger import _assign

    _assign(deal, path, _coerce(path, value))


def _coerce(path: str, value):
    from butter.schemas.deal import Party

    if path.startswith("parties.") and isinstance(value, dict):
        return Party.model_validate(value)
    return value
```

- [ ] **Step 4: Run to verify pass**

```bash
uv run pytest tests/unit/test_tiebreaker.py -v
```
Expected: both PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/
git commit -m "feat(backend): LLM tiebreaker for cosmetic conflicts only"
```

---

## Task 12: Upload artifact + run intake endpoint

**Files:**
- Modify: `backend/src/butter/routes/documents.py` (create new file)
- Modify: `backend/src/butter/main.py`
- Modify: `backend/src/butter/routes/deals.py` (add ingest endpoint)
- Create: `backend/tests/integration/test_intake.py`

- [ ] **Step 1: Write failing test**

`backend/tests/integration/test_intake.py`:
```python
import io
import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from butter.auth import ClerkUser, require_user
from butter.intake.orchestrator import ExtractionInput, ExtractionResult, IntakeOrchestrator
from butter.main import create_app
from butter.models.document import DocumentKind
from butter.schemas.deal import DealFacts, Party, PartyRole, Property, Terms


class _StubOrchestrator:
    def __init__(self):
        self.runs = 0

    async def run(self, inputs):
        self.runs += 1
        outputs = []
        for i in inputs:
            if "MLS" in i.content_blocks[0]["text"]:
                facts = DealFacts(property=Property(address="123 Main St", county="Montgomery"))
                outputs.append(ExtractionResult(doc_id=i.doc_id, kind=DocumentKind.MLS_LISTING, facts=facts))
            else:
                facts = DealFacts()
                facts.parties.buyers = [Party(role=PartyRole.BUYER, name="Jane Doe")]
                facts.terms = Terms(price=650_000, financing_type="conventional")
                outputs.append(ExtractionResult(doc_id=i.doc_id, kind=DocumentKind.PRE_APPROVAL, facts=facts))
        return outputs


@pytest.mark.asyncio
async def test_intake_endpoint_merges_uploaded_docs(db_engine, monkeypatch):
    from butter.db import make_sessionmaker
    from butter.routes import deals as deals_route
    from butter.routes import documents as docs_route

    factory = make_sessionmaker(db_engine)
    monkeypatch.setattr(deals_route, "session_factory", factory)
    monkeypatch.setattr(docs_route, "session_factory", factory)
    monkeypatch.setattr(docs_route, "get_orchestrator", lambda: _StubOrchestrator())
    monkeypatch.setattr(docs_route, "get_tiebreaker", lambda: _NoopTiebreaker())
    monkeypatch.setattr(docs_route, "put_artifact", lambda key, body, ct: None)

    app = create_app()
    app.dependency_overrides[require_user] = lambda: ClerkUser(
        clerk_user_id="user_1", email="agent@example.com"
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal = await client.post("/deals", json={})
        deal_id = deal.json()["id"]

        files = [
            ("artifacts", ("mls.txt", b"MLS listing snippet", "text/plain")),
            ("artifacts", ("preapp.txt", b"pre-approval text", "text/plain")),
        ]
        resp = await client.post(f"/deals/{deal_id}/artifacts", files=files)
        assert resp.status_code == 200

        get = await client.get(f"/deals/{deal_id}")
        deal_payload = get.json()["deal"]
        assert deal_payload["property"]["address"] == "123 Main St"
        assert deal_payload["terms"]["price"] == 650_000
        assert deal_payload["parties"]["buyers"][0]["name"] == "Jane Doe"
        assert deal_payload["situation_flags"].get("gcaar_region") is True
        prov = deal_payload["provenance"]["fields"]
        assert prov["property.address"]["source_doc_id"]
        assert prov["terms.price"]["source_doc_id"]


class _NoopTiebreaker:
    async def resolve(self, deal):
        return deal
```

- [ ] **Step 2: Run to verify fail**

```bash
uv run pytest tests/integration/test_intake.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'butter.routes.documents'`.

- [ ] **Step 3: Implement documents route**

`backend/src/butter/routes/documents.py`:
```python
import uuid
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from butter.auth import ClerkUser, require_user
from butter.config import get_settings
from butter.db import make_engine, make_sessionmaker
from butter.intake.classifier import DocumentClassifier
from butter.intake.extractor import DealFactsExtractor
from butter.intake.merger import merge_partials
from butter.intake.orchestrator import ExtractionInput, IntakeOrchestrator
from butter.intake.tiebreaker import CosmeticTiebreaker
from butter.llm.client import LLMClient
from butter.models import DealRow, Document, DocumentKind
from butter.schemas.deal import Deal
from butter.storage import StorageClient

router = APIRouter(prefix="/deals", tags=["documents"])

session_factory: async_sessionmaker[AsyncSession] = make_sessionmaker(make_engine())


def _storage() -> StorageClient:
    s = get_settings()
    return StorageClient(
        bucket=s.r2_bucket,
        endpoint_url=s.r2_endpoint_url or None,
        access_key_id=s.r2_access_key_id,
        secret_access_key=s.r2_secret_access_key,
    )


def put_artifact(key: str, body: bytes, content_type: str) -> None:
    _storage().put(key, body, content_type)


def get_orchestrator() -> IntakeOrchestrator:
    s = get_settings()
    llm = LLMClient(api_key=s.anthropic_api_key)
    return IntakeOrchestrator(
        classifier=DocumentClassifier(llm=llm),
        extractor=DealFactsExtractor(llm=llm),
    )


def get_tiebreaker() -> CosmeticTiebreaker:
    s = get_settings()
    return CosmeticTiebreaker(llm=LLMClient(api_key=s.anthropic_api_key))


def _content_blocks(filename: str, body: bytes, content_type: str) -> list[dict]:
    if content_type.startswith("text/"):
        return [{"type": "text", "text": body.decode("utf-8", errors="replace")}]
    if content_type == "application/pdf":
        import base64

        return [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": base64.b64encode(body).decode("ascii"),
                },
            }
        ]
    if content_type.startswith("image/"):
        import base64

        return [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": content_type,
                    "data": base64.b64encode(body).decode("ascii"),
                },
            }
        ]
    return [{"type": "text", "text": f"[{filename}] (unsupported content-type {content_type})"}]


@router.post("/{deal_id}/artifacts")
async def upload_artifacts(
    deal_id: str,
    artifacts: list[UploadFile],
    user: ClerkUser = Depends(require_user),
) -> dict:
    if not artifacts:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "no artifacts uploaded")

    async with session_factory() as session:
        deal_row = await session.get(DealRow, deal_id)
        if deal_row is None or deal_row.owner_user_id != user.clerk_user_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND)

        # Persist artifacts to storage and DB.
        inputs: list[ExtractionInput] = []
        for upload in artifacts:
            body = await upload.read()
            key = f"docs/{deal_id}/{uuid.uuid4()}-{upload.filename}"
            put_artifact(key, body, upload.content_type or "application/octet-stream")
            doc = Document(
                deal_id=deal_id,
                owner_user_id=user.clerk_user_id,
                kind=DocumentKind.UNKNOWN,
                storage_key=key,
                original_filename=upload.filename or "upload",
                content_type=upload.content_type or "application/octet-stream",
                size_bytes=len(body),
            )
            session.add(doc)
            await session.flush()
            inputs.append(
                ExtractionInput(
                    doc_id=doc.id,
                    content_blocks=_content_blocks(
                        upload.filename or "upload",
                        body,
                        upload.content_type or "application/octet-stream",
                    ),
                )
            )

        results = await get_orchestrator().run(inputs)
        deal = merge_partials(results)
        deal = await get_tiebreaker().resolve(deal)

        # Update document kinds from results.
        for r in results:
            doc = await session.get(Document, r.doc_id)
            if doc:
                doc.kind = r.kind

        deal_row.payload = deal.model_dump(mode="json")
        await session.commit()
        return {"id": deal_id, "deal": deal_row.payload}
```

Update `backend/src/butter/main.py`:
```python
from fastapi import FastAPI

from butter.routes import deals, documents, health


def create_app() -> FastAPI:
    app = FastAPI(title="butter", version="0.1.0")
    app.include_router(health.router)
    app.include_router(deals.router)
    app.include_router(documents.router)
    return app


app = create_app()
```

- [ ] **Step 4: Run to verify pass**

```bash
uv run pytest tests/integration/test_intake.py -v
```
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/
git commit -m "feat(backend): upload-artifacts endpoint orchestrates intake pipeline"
```

---

## Task 13: PATCH /deals/{id} for agent corrections

**Files:**
- Modify: `backend/src/butter/routes/deals.py`
- Create: `backend/tests/integration/test_correction.py`

- [ ] **Step 1: Write failing test**

`backend/tests/integration/test_correction.py`:
```python
import pytest
from httpx import ASGITransport, AsyncClient

from butter.auth import ClerkUser, require_user
from butter.main import create_app


@pytest.mark.asyncio
async def test_agent_can_override_a_field(db_engine, monkeypatch):
    from butter.db import make_sessionmaker
    from butter.routes import deals as deals_route

    factory = make_sessionmaker(db_engine)
    monkeypatch.setattr(deals_route, "session_factory", factory)

    app = create_app()
    app.dependency_overrides[require_user] = lambda: ClerkUser(
        clerk_user_id="user_1", email="agent@example.com"
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_resp = await client.post("/deals", json={})
        deal_id = deal_resp.json()["id"]

        patch = await client.patch(
            f"/deals/{deal_id}",
            json={
                "overrides": [
                    {"path": "property.address", "value": "456 Oak Ave"}
                ]
            },
        )
        assert patch.status_code == 200

        get = await client.get(f"/deals/{deal_id}")
        deal_payload = get.json()["deal"]
        assert deal_payload["property"]["address"] == "456 Oak Ave"
        prov = deal_payload["provenance"]["fields"]["property.address"]
        assert prov["agent_override"] is True
        assert prov["extracted_value"] == "456 Oak Ave"
```

- [ ] **Step 2: Run to verify fail**

```bash
uv run pytest tests/integration/test_correction.py -v
```
Expected: FAIL — PATCH endpoint not implemented.

- [ ] **Step 3: Implement PATCH endpoint**

Append to `backend/src/butter/routes/deals.py`:
```python
from pydantic import BaseModel

from butter.intake.merger import _assign  # noqa: F401 — internal helper reuse


class OverrideEntry(BaseModel):
    path: str
    value: object


class DealPatch(BaseModel):
    overrides: list[OverrideEntry]


@router.patch("/{deal_id}")
async def patch_deal(
    deal_id: str,
    patch: DealPatch,
    user: ClerkUser = Depends(require_user),
) -> dict:
    async with session_factory() as session:
        row = await session.get(DealRow, deal_id)
        if row is None or row.owner_user_id != user.clerk_user_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        deal = Deal.model_validate(row.payload)

        for entry in patch.overrides:
            _assign(deal, entry.path, entry.value)
            field = deal.provenance.fields.setdefault(
                entry.path,
                __import__("butter.schemas.deal", fromlist=["FieldProvenance"]).FieldProvenance(),
            )
            field.extracted_value = entry.value
            field.agent_override = True
            field.confidence = 1.0
            field.conflicts = []

        row.payload = deal.model_dump(mode="json")
        await session.commit()
        return {"id": deal_id, "deal": row.payload}
```

- [ ] **Step 4: Run to verify pass**

```bash
uv run pytest tests/integration/test_correction.py -v
```
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/
git commit -m "feat(backend): PATCH /deals endpoint for agent corrections"
```

---

## Task 14: End-to-end pipeline test

**Files:**
- Create: `backend/tests/integration/test_e2e.py`
- Create: `backend/tests/fixtures/docs/mls_sample.txt`
- Create: `backend/tests/fixtures/docs/preapproval_sample.txt`

- [ ] **Step 1: Add document fixtures**

`backend/tests/fixtures/docs/mls_sample.txt`:
```
MRIS #MDMC2098765 — Active
123 Main Street, Bethesda, MD 20814 (Montgomery County)
Single Family Residence | Built 1972 | 2,400 sqft
List price: $649,900
HOA: Bethesda Greens HOA | $120/mo
Listing agent: Sarah Klein, Long & Foster, sarah@longfoster.com, (301) 555-0144
```

`backend/tests/fixtures/docs/preapproval_sample.txt`:
```
Acme Mortgage Co.
Pre-Approval Letter

This letter certifies that Jane Doe (jane.doe@example.com) is pre-approved for
a conventional loan of up to $520,000 with $130,000 down. Term: 30 years.

Loan officer: Mark Rivera | Acme Mortgage | mark@acmemtg.com | (240) 555-0099
```

- [ ] **Step 2: Write E2E test (uses stub orchestrator with realistic outputs)**

`backend/tests/integration/test_e2e.py`:
```python
import pytest
from httpx import ASGITransport, AsyncClient

from butter.auth import ClerkUser, require_user
from butter.intake.orchestrator import ExtractionResult
from butter.main import create_app
from butter.models.document import DocumentKind
from butter.schemas.deal import DealFacts, Party, PartyRole, Property, Terms


class _ScriptedOrchestrator:
    async def run(self, inputs):
        out = []
        for i in inputs:
            text = i.content_blocks[0]["text"]
            if "MRIS" in text:
                facts = DealFacts(
                    property=Property(
                        address="123 Main Street",
                        county="Montgomery",
                        type="SFR",
                        year_built=1972,
                        hoa_name="Bethesda Greens HOA",
                    ),
                    terms=Terms(price=649_900),
                    situation_flags={"hoa": True},
                    confidences={"property.address": 0.95, "terms.price": 0.95},
                )
                facts.parties.listing_agent = Party(
                    role=PartyRole.LISTING_AGENT,
                    name="Sarah Klein",
                    email="sarah@longfoster.com",
                    company="Long & Foster",
                )
                out.append(ExtractionResult(doc_id=i.doc_id, kind=DocumentKind.MLS_LISTING, facts=facts))
            else:
                facts = DealFacts(
                    terms=Terms(financing_type="conventional", down_payment=130_000),
                    confidences={"terms.financing_type": 0.95},
                )
                facts.parties.buyers = [
                    Party(role=PartyRole.BUYER, name="Jane Doe", email="jane.doe@example.com")
                ]
                facts.parties.lender = Party(role=PartyRole.LENDER, name="Acme Mortgage", company="Acme Mortgage")
                out.append(ExtractionResult(doc_id=i.doc_id, kind=DocumentKind.PRE_APPROVAL, facts=facts))
        return out


class _NoopTiebreaker:
    async def resolve(self, deal):
        return deal


@pytest.mark.asyncio
async def test_e2e_md_residential_offer_flow(db_engine, monkeypatch, tmp_path):
    from butter.db import make_sessionmaker
    from butter.routes import deals as deals_route
    from butter.routes import documents as docs_route

    factory = make_sessionmaker(db_engine)
    monkeypatch.setattr(deals_route, "session_factory", factory)
    monkeypatch.setattr(docs_route, "session_factory", factory)
    monkeypatch.setattr(docs_route, "get_orchestrator", lambda: _ScriptedOrchestrator())
    monkeypatch.setattr(docs_route, "get_tiebreaker", lambda: _NoopTiebreaker())
    monkeypatch.setattr(docs_route, "put_artifact", lambda key, body, ct: None)

    app = create_app()
    app.dependency_overrides[require_user] = lambda: ClerkUser(
        clerk_user_id="user_1", email="agent@example.com"
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]

        mls = open("tests/fixtures/docs/mls_sample.txt", "rb").read()
        pre = open("tests/fixtures/docs/preapproval_sample.txt", "rb").read()
        resp = await client.post(
            f"/deals/{deal_id}/artifacts",
            files=[
                ("artifacts", ("mls.txt", mls, "text/plain")),
                ("artifacts", ("preapp.txt", pre, "text/plain")),
            ],
        )
        assert resp.status_code == 200

        # Agent corrects one field
        patch = await client.patch(
            f"/deals/{deal_id}",
            json={"overrides": [{"path": "terms.price", "value": 645_000}]},
        )
        assert patch.status_code == 200

        final = (await client.get(f"/deals/{deal_id}")).json()["deal"]

        assert final["property"]["address"] == "123 Main Street"
        assert final["property"]["county"] == "Montgomery"
        assert final["property"]["year_built"] == 1972
        assert final["terms"]["price"] == 645_000
        assert final["terms"]["financing_type"] == "conventional"
        assert final["terms"]["down_payment"] == 130_000
        assert final["parties"]["buyers"][0]["name"] == "Jane Doe"
        assert final["parties"]["listing_agent"]["name"] == "Sarah Klein"
        assert final["parties"]["lender"]["name"] == "Acme Mortgage"
        assert final["situation_flags"]["pre_1978"] is True
        assert final["situation_flags"]["gcaar_region"] is True
        assert final["provenance"]["fields"]["terms.price"]["agent_override"] is True
```

- [ ] **Step 3: Run the full test suite**

From `backend/`:
```bash
uv run pytest -v
```
Expected: every test PASSES. Total time under ~10 seconds (no live LLM calls).

- [ ] **Step 4: Verify lint**

```bash
uv run ruff check src tests
```
Expected: no errors. If there are unused-import or other auto-fixable warnings, run `uv run ruff check --fix src tests` and re-run.

- [ ] **Step 5: Commit**

```bash
git add backend/
git commit -m "test(backend): end-to-end intake + correction integration test"
```

- [ ] **Step 6: Push to origin**

```bash
git push origin main
```

---

## Self-review checklist

After all tasks are complete, verify:

1. **Spec coverage** — every line item in the spec's "Subsystem 1: Intake extraction pipeline" section maps to one of Tasks 6–14. Confirm:
   - Multimodal intake (text / PDF / image): handled by `_content_blocks` in Task 12
   - Per-doc classification + extraction: Tasks 7, 8
   - Parallel execution: Task 9
   - Deterministic merge + LLM tiebreaker for cosmetics only: Tasks 10, 11
   - Provenance per field with `source_doc_id`, `extracted_value`, `confidence`, `agent_override`: Tasks 5, 10, 13
   - Validation rules and required-fields: deferred — covered by frontend (Plan 3) and rules engine (Plan 2)

2. **All tests pass without a live Anthropic key.** Fake/stub LLM clients are used throughout; the only place a real `anthropic.Anthropic` instance is constructed is `LLMClient.__init__` when `_anthropic` is not provided — and that is only exercised when a real API key is configured.

3. **No tasks leave placeholder code.** Skim each Task's code blocks — every function has a real body.

4. **Type names match across tasks:** `Deal`, `DealFacts`, `Party`, `PartyRole`, `Property`, `Terms`, `Contingencies`, `Provenance`, `FieldProvenance`, `ExtractionInput`, `ExtractionResult`, `ToolCall`, `LLMClient`, `IntakeOrchestrator`, `DocumentClassifier`, `DealFactsExtractor`, `CosmeticTiebreaker`, `StorageClient`, `ClerkUser`, `ClerkAuth`, `DealRow`, `Document`, `DocumentKind` — used consistently.

5. **DRY**: `_assign` and `_content_blocks` are the only helpers shared across tasks; both are imported, not duplicated. The merger's `_assign` is intentionally reused by both the tiebreaker (Task 11) and the PATCH endpoint (Task 13).

6. **YAGNI**: no Plan 2 (form filling) or Plan 3 (frontend) concerns leak in. Deliverable is purely a backend API.

7. **Commits**: one commit per task = 14 commits total on `main` plus the spec commit.

---

## What's next

Plan 2 (form templates + selection + filler) consumes the `Deal` produced here. The schema in `butter.schemas.deal.Deal` is the stable contract — Plan 2 reads it, Plan 3 (frontend) reads and writes it via the endpoints defined here.
