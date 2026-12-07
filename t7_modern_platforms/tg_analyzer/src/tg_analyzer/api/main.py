from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from tg_analyzer.api.routers import router as channels_router
from tg_analyzer.dto import ChannelNotFoundError

def create_app():
    app = FastAPI(
        title="TG Analyzer API",
        description="Бэкенд для анализа Telegram-каналов",
        version="0.1.0"
    )

    app.add_middleware(GZipMiddleware, minimum_size=512)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"], 
        allow_headers=["*"], 
    )

    @app.exception_handler(ChannelNotFoundError)
    async def channel_not_found_handler(request: Request, error: ChannelNotFoundError):
        return JSONResponse(status_code=404, content=error.to_dict())

    app.include_router(channels_router)

    return app

app = create_app()

