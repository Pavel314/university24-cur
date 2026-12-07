from collections.abc import AsyncGenerator
from datetime import timedelta
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from tg_analyzer.config import CONF
from tg_analyzer.db.connection import DBManager
from tg_analyzer.services.analytics_service import AnalyticsService, ChannelDataProvider
from tg_analyzer.services.tg_manager import TgManager
from tg_analyzer.services.sync_manager import SyncManager
from tg_analyzer.services.text_parser import TextParser

_TEXT_PARSER = TextParser(preview_width=128)
_DB_MANAGER = DBManager(CONF.db.url)
_TG_MANAGER = TgManager(
    text_parser=_TEXT_PARSER,
    session_path=CONF.tg.session_path,
    api_id=CONF.tg.api_id,
    api_hash=CONF.tg.api_hash
)
_SYNC_MANAGER = SyncManager(
    db_manager=_DB_MANAGER,
    tg_manager=_TG_MANAGER,
    updated_ttl=CONF.sync.updated_ttl,
    last_viewed_ttl=CONF.sync.last_viewed_ttl,
    hot_count=CONF.sync.hot_count,
    cold_count=CONF.sync.cold_count,
    max_channels=CONF.sync.max_channels,
)

_CHANNEL_DATA_PROVIDER = ChannelDataProvider(_DB_MANAGER)
_ANALYTICS_SERVICE = AnalyticsService(data_provider=_CHANNEL_DATA_PROVIDER)


async def get_db_session():
    async with _DB_MANAGER.session() as session:
        yield session

def get_tg_manager(): return _TG_MANAGER
def get_sync_manager(): return _SYNC_MANAGER
def get_analytics_service(): return _ANALYTICS_SERVICE

