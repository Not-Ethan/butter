from fastapi import FastAPI

from butter.routes import deals, documents, health


def create_app() -> FastAPI:
    app = FastAPI(title="butter", version="0.1.0")
    app.include_router(health.router)
    app.include_router(deals.router)
    app.include_router(documents.router)
    return app


app = create_app()
