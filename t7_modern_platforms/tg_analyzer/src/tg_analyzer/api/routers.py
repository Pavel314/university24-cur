from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from tg_analyzer.api.dependencies import get_db_session, get_sync_manager, get_analytics_service
from tg_analyzer.services.sync_manager import SyncManager
from tg_analyzer.services.analytics_service import AnalyticsService
from tg_analyzer.dto import ChannelAnalyticsDTO
from .. import text_utils

router = APIRouter(prefix="/api/v1/channels", tags=["Channels & Analytics"])

def get_parsed_username(username: str):
    parsed = text_utils.parse_username(username)
    if parsed is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid Telegram username or ID: '{username}'",
        )
    return parsed

def get_parsed_timezone(tz: str = "UTC"):
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid timezone: {tz}",
        )

@router.post("/sync")
async def sync_channel(username:str|int = Depends(get_parsed_username),  sync_manager: SyncManager = Depends(get_sync_manager)):
    changes = await sync_manager.sync_channel(username)
    return {"username": username, "rows_affected": changes}

@router.get("/analytics", response_model=ChannelAnalyticsDTO)
async def get_analytics(username: str|int = Depends(get_parsed_username),tz: ZoneInfo = Depends(get_parsed_timezone), analytics_service: AnalyticsService = Depends(get_analytics_service)):
    return await analytics_service.get_report(username, tz)