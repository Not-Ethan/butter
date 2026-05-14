from fastapi import FastAPI

from butter.routes import deals, health


def create_app() -> FastAPI:
    app = FastAPI(title="butter", version="0.1.0")
    app.include_router(health.router)
    app.include_router(deals.router)
    return app


app = create_app()
