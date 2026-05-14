from fastapi import FastAPI

from butter.routes import deals, documents, health, packets


def create_app() -> FastAPI:
    app = FastAPI(title="butter", version="0.1.0")
    app.include_router(health.router)
    app.include_router(deals.router)
    app.include_router(documents.router)
    app.include_router(packets.router)
    return app


app = create_app()
