from dataclasses import dataclass
from dataclasses import asdict as dataclass_asdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import ARRAY, BigInteger, DateTime, ForeignKey, Integer, SmallInteger, String, Text, Boolean, TypeDecorator, UniqueConstraint, create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.dialects.postgresql import JSONB

from tg_analyzer.db.connection import Base
from ..dto import Lemma, ParsedTextDTO, PartOfSpeech, PostMetricsDTO, PostType

class ChannelDB(Base):
    __tablename__ = "channels"

    #==IDENTIFIERS==
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    usernames: Mapped[list[str]] = mapped_column(ARRAY(String(255)), nullable=False) #NFT usernames is possible
    title: Mapped[str] = mapped_column(String(255), nullable=False)

    #==POPULARITY==
    subscribers_count: Mapped[int] = mapped_column(Integer, default=0)

    #==LIFECYCLE==
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_viewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    
    #==Python only (not stored)==
    posts: Mapped[list["PostDB"]] = relationship(back_populates="channel", cascade="all, delete-orphan")

@dataclass(frozen=True, slots=True)
class PostData:
    metrics:PostMetricsDTO
    parsed_text: ParsedTextDTO

    @classmethod
    def from_dict(cls, data: dict[str, Any]):
        pm = data["metrics"]
        pt = data["parsed_text"]
        return cls(
            metrics=PostMetricsDTO(
                views=pm["views"],
                forwards=pm["forwards"],
                comments_count=pm["comments_count"],
                reactions=pm["reactions"],
            ),
            parsed_text=ParsedTextDTO(
                preview_text=pt["preview_text"],
                users=tuple(pt["users"]),
                urls=tuple(pt["urls"]),
                hashtags=tuple(pt["hashtags"]),
                emojis=pt["emojis"],
                char_count=pt["char_count"],
                word_count=pt["word_count"],
                line_count=pt["line_count"],
                paragraph_count=pt["paragraph_count"],
                lemmas=tuple(Lemma(word, PartOfSpeech(pos)) for word, pos in pt["lemmas"]),
                lexical_diversity=pt["lexical_diversity"],
                water_percentage=pt["water_percentage"],
            ),
        )
    
class PostDataType(TypeDecorator):
    impl = JSONB
    cache_ok = True
    def process_bind_param(self, value: PostData | None, dialect):
        return dataclass_asdict(value) if value is not None else None
    def process_result_value(self, value: dict | None, dialect):
        return PostData.from_dict(value) if value is not None else None

class PostDB(Base):
    __tablename__ = "posts"
    __table_args__ = (UniqueConstraint("channel_id", "tg_post_id", name="uq_channel_post"),)

    #==IDENTIFIERS==
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True, nullable=False)
    tg_post_id: Mapped[int] = mapped_column(BigInteger, nullable=False) #Just a counter in term of Telegram
    tg_grouped_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    #==CONTENT==
    post_type: Mapped[PostType] = mapped_column(String(32), nullable=False)
    post_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    post_data: Mapped[PostData] = mapped_column(PostDataType, nullable=False)

    #==DATES==
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)

    #==Python only (not stored)==
    channel: Mapped[ChannelDB] = relationship(back_populates="posts")