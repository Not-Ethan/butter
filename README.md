# Butter

A backend prototype for turning real-estate document facts into structured deals and filled PDF forms. Includes document classification/extraction, field provenance and corrections, form selection, and deterministic PDF field mapping.

![Form-filling demo](demo/preview.png)

[Watch the demo](demo/demo.mp4)

## Try the credential-free form demo

Python 3.12+:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e './backend[dev]'
python demo/fill_offer.py
```

The script uses fictional deal facts and a synthetic test template, runs the real Butter field mapper, and writes `demo/output/filled-offer.pdf`. It checks the resulting PDF field values. No API key, database, cloud storage, or account is needed for this demo.

The demo covers deterministic form filling, not live LLM extraction. Its PDF is a synthetic test form, not a ready-to-sign transaction document.

## Tests

```sh
cd backend
pytest
```

The suite includes unit tests and in-process integration tests using an isolated SQLite database and mocked external services.

## Backend

FastAPI, Pydantic, SQLAlchemy, Anthropic extraction, and PDF AcroForms. Backend configuration is documented in `backend/.env.example`. Live extraction and deployed services require your own credentials and infrastructure. The frontend is not part of this repository.

- `backend/src/butter/intake/`: extract, merge, and reconcile document facts.
- `backend/src/butter/forms/`: select templates, evaluate fields, and fill PDFs.
- `backend/src/butter/routes/`: deal, document, and packet API routes.
- `backend/tests/`: synthetic fixtures and verification.

This is a prototype; the design documents describe both implemented components and intended product behavior.
