from contextlib import asynccontextmanager
import re
from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase
from collections.abc import AsyncGenerator

from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


class Base(DeclarativeBase):
    pass

class DBManager:
    def __init__(self, url: str | URL, echo: bool = False, pool_size: int = 5, max_overflow: int = 10):
        self.engine: AsyncEngine = create_async_engine(url=url, echo=echo, pool_size=pool_size, max_overflow=max_overflow, pool_pre_ping=True)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(bind=self.engine, class_=AsyncSession, autoflush=False, expire_on_commit=False)

    @asynccontextmanager
    async def session(self):
        async with self.session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    @asynccontextmanager
    async def lifespan(self):
        try:
            yield
        finally:
            await self.engine.dispose()


class DBUtils:
    @staticmethod
    async def create_tables(eng: AsyncEngine) -> None:
        import tg_analyzer.db.tables
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    @staticmethod
    def create_db(db_sync_url: URL):
        from sqlalchemy_utils import create_database, database_exists
        if not database_exists(db_sync_url):
            create_database(db_sync_url)

    @staticmethod
    def wipe_db(db_sync_url: URL):
        from sqlalchemy import create_engine
        eng = create_engine(url=db_sync_url)
        try:
            with eng.begin() as conn:
                conn.execute(text("DROP SCHEMA public CASCADE;"))
                conn.execute(text("CREATE SCHEMA public;"))
        finally:
            eng.dispose()

    # @staticmethod
    # async def wipe_db(eng: AsyncEngine) -> None:
    #     async with eng.begin() as conn:
    #         await conn.execute(text("DROP SCHEMA public CASCADE;"))
    #         await conn.execute(text("CREATE SCHEMA public;"))