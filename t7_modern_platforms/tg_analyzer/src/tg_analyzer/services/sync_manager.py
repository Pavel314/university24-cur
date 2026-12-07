import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from tg_analyzer.db import crud
from tg_analyzer.db.connection import DBManager
from tg_analyzer.db.tables import ChannelDB
from .tg_manager import ChannelNotFoundError, TgManager
from telethon.tl.types import Channel as TgChannel

@dataclass(frozen=True, slots=True)
class SyncedChannelResult:
    current: int
    total: int
    tg_id: int
    title: str
    affected_rows: int
    is_deleted: bool


class SyncManager:
    def __init__(self, db_manager: DBManager, tg_manager: TgManager, updated_ttl:timedelta, last_viewed_ttl:timedelta, hot_count: int, cold_count: int, max_channels:int):
        self.db = db_manager
        self.tg = tg_manager
        self.updated_ttl = updated_ttl
        self.viewed_ttl = last_viewed_ttl
        self.hot_count = hot_count
        self.cold_count = cold_count
        self.max_channels = max_channels

    @property
    def total_count(self): return self.hot_count + self.cold_count
   
    async def _resolve_name_or_delete_channel(self, tgid_or_username: int | str, db_channel:ChannelDB|None):
        try:
            return await self.tg.resolve_name(tgid_or_username)
        except ChannelNotFoundError:
            if db_channel is not None:
                async with self.db.session() as session:
                    await crud.delete_channel_by_id(session, db_channel.id)
                    await session.commit()
            raise

    async def _core_sync(self, limit: int, tgid_or_username: int | str, db_channel:ChannelDB|None) -> int:
        channel_name = db_channel.tg_id if db_channel is not None else tgid_or_username
        tg_channel = await self._resolve_name_or_delete_channel(channel_name, db_channel)
        dto_channel = await self.tg.fetch_channel(tg_channel)
        dto_posts = await self.tg.fetch_posts(tg_channel, limit=limit)

        async with self.db.session() as session:
            channel_id =(await crud.update_channel(session, dto_channel)).id
            deleted = await crud.delete_posts_in_range(session, channel_id, [p.tg_post_id for p in dto_posts])
            updated = await crud.update_channel_posts(session, channel_id, dto_posts)
            trimmed = await crud.trim_channel_posts(session, channel_id, max_limit=self.total_count)
            trimmed_channels = await crud.trim_channels(session, max_limit=self.max_channels)
            await session.commit()

        return deleted + updated + trimmed + trimmed_channels


    async def sync_channel(self, tgid_or_username: int | str, check_ttl:bool=True):        
        async with self.db.session() as session:
            db_channel = await crud.get_channel_by_tgid_or_username(session, tgid_or_username)
        limit = self.total_count
        if db_channel is not None and check_ttl:
            is_fresh = datetime.now(timezone.utc) - db_channel.updated_at.astimezone(timezone.utc) <= self.updated_ttl
            if is_fresh: return -1 #TODO Should I update last viewed? [Currently this updated in ChannelDataProvider.get_channel, so all right]
            limit = self.hot_count
        async with self.tg.lifespan():
            return await self._core_sync(limit, tgid_or_username, db_channel)
        

    async def sync_all_database(self, delay: float = 1.0):
        async with self.db.session() as session:
            await crud.delete_expired_channels(session, self.viewed_ttl)
            await session.commit()
            db_channels = await crud.get_all_channels(session)

        total = len(db_channels)
        if total==0: return

        async with self.tg.lifespan():
            for ind, db_channel in enumerate(db_channels, start=1):
                await asyncio.sleep(delay)
                try:
                    affected_rows = await self._core_sync(self.total_count, db_channel.tg_id, db_channel)
                    is_deleted = False
                except ChannelNotFoundError:
                    affected_rows = 0
                    is_deleted = True

                yield SyncedChannelResult(
                    current=ind,
                    total=total,
                    tg_id=db_channel.tg_id,
                    title=db_channel.title,
                    affected_rows=affected_rows,
                    is_deleted=is_deleted
                )