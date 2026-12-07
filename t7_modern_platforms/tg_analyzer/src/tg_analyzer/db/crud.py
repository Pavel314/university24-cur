from datetime import datetime, timedelta, timezone
from sqlalchemy import any_, func, or_, select, update, delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from .tables import ChannelDB, PostDB, PostData
from ..dto import ChannelDTO, PostDTO

def _utc_now(): return datetime.now(timezone.utc)

async def get_channel_by_username(session: AsyncSession, username: str):
    request = select(ChannelDB).where(username == any_(ChannelDB.usernames))
    request = request.order_by(ChannelDB.updated_at.desc()).limit(1)
    result = await session.execute(request)
    return result.scalar_one_or_none()

async def get_channel_by_tg_id(session: AsyncSession, tg_id: int) -> ChannelDB | None:
    request = select(ChannelDB).where(ChannelDB.tg_id == tg_id)
    result = await session.execute(request)
    return result.scalar_one_or_none()

async def get_channel_by_id(session: AsyncSession, channel_id: int) -> ChannelDB | None:
    request = select(ChannelDB).where(ChannelDB.id == channel_id)
    result = await session.execute(request)
    return result.scalar_one_or_none()

async def get_channel_by_tgid_or_username(session: AsyncSession, tgid_or_username: int | str) -> ChannelDB | None:
    if isinstance(tgid_or_username, int):
        return await get_channel_by_tg_id(session, tgid_or_username)
    return await get_channel_by_username(session, tgid_or_username)

async def get_all_channels(session: AsyncSession):
    request = select(ChannelDB).order_by(ChannelDB.updated_at.asc())
    result = await session.execute(request)
    return result.scalars().all()

async def delete_channel_by_id(session: AsyncSession, channel_id: int) -> bool:
    request = delete(ChannelDB).where(ChannelDB.id == channel_id)
    result = await session.execute(request)
    return (result.rowcount or 0) > 0

async def update_channel(session: AsyncSession, data: ChannelDTO) -> ChannelDB:
    now = _utc_now()
    common_data = {
        "usernames": data.usernames,
        "title": data.title,
        "subscribers_count": data.subscribers_count,
        "updated_at": now,
        # "last_viewed_at": now,
    }

    request = (
        pg_insert(ChannelDB)
        .values(
            tg_id=data.tg_id,
            last_viewed_at=now,
            **common_data,
        )
        .on_conflict_do_update(
            index_elements=[ChannelDB.tg_id],
            set_=common_data,
        )
        .returning(ChannelDB)
    )

    result = await session.execute(request)
    await session.flush()
    return result.scalar_one()


async def get_channel_posts(session: AsyncSession, channel_id: int, since: datetime | None = None, limit: int | None = None) -> list[PostDB]:
    request = select(PostDB).where(PostDB.channel_id == channel_id).order_by(PostDB.published_at.desc())
    if since is not None:
        request = request.where(PostDB.published_at >= since)
    if limit is not None:
        request = request.limit(limit)
    result = await session.execute(request)
    return list(result.scalars().all())


async def update_last_viewed_at(session: AsyncSession, channel_id: int):
    request = update(ChannelDB).where(ChannelDB.id == channel_id).values(last_viewed_at=_utc_now())
    await session.execute(request)


async def delete_posts_in_range(session: AsyncSession, channel_id: int, tg_posts_ids: list[int]):
    if not tg_posts_ids: return 0
    request = delete(PostDB).where(
            PostDB.channel_id == channel_id,
            PostDB.tg_post_id >= min(tg_posts_ids),
            PostDB.tg_post_id <= max(tg_posts_ids),
            PostDB.tg_post_id.not_in(tg_posts_ids))
    result = await session.execute(request)
    return result.rowcount or 0

async def update_channel_posts(session: AsyncSession, channel_id: int, posts: list[PostDTO]) -> int:
    if not posts: return 0

    def create_common_post(post: PostDTO):
        return {
            "post_type":post.post_type,
            "post_text": post.text,
            "post_data": PostData(post.metrics, post.parsed_text),
            "edited_at": post.edited_at,
        }

    
    posts_dict = [
        {
            "channel_id": channel_id,
            "tg_post_id": post.tg_post_id,
            "tg_grouped_id": post.tg_grouped_id,
            "published_at": post.published_at,
            **create_common_post(post),
        }
        for post in posts
    ]

    insert_request = pg_insert(PostDB).values(posts_dict)
    common_keys = list(create_common_post(posts[0]).keys())
    
    request = insert_request.on_conflict_do_update(
        constraint="uq_channel_post",
        set_={
            key: getattr(insert_request.excluded, key)
            for key in common_keys
        },
        where=or_(*(getattr(PostDB, key).is_distinct_from(getattr(insert_request.excluded, key))for key in common_keys))
    )
    result = await session.execute(request)
    return result.rowcount or 0

async def trim_channel_posts(session: AsyncSession, channel_id: int, max_limit: int):
    count_request = select(func.count()).where(PostDB.channel_id == channel_id)
    count = await session.scalar(count_request) or 0
    if count <= max_limit: return 0
    request = select(PostDB.tg_post_id).where(PostDB.channel_id == channel_id).order_by(PostDB.published_at.desc()).offset(max_limit - 1).limit(1)
    id_boundary = await session.scalar(request)
    if id_boundary is not None:
        delete_query = delete(PostDB).where(PostDB.channel_id == channel_id, PostDB.tg_post_id < id_boundary)
        result = await session.execute(delete_query)
        return result.rowcount or 0
    return 0

async def trim_channels(session: AsyncSession, max_limit: int):
    kept_request = select(ChannelDB.id).order_by(ChannelDB.last_viewed_at.desc(), ChannelDB.id.desc()).limit(max_limit)
    kept_result = await session.execute(kept_request)
    kept_inds = kept_result.scalars().all()
    if not kept_inds: return 0
    request = delete(ChannelDB).where(ChannelDB.id.not_in(kept_inds))
    result = await session.execute(request)
    return result.rowcount or 0

async def delete_expired_channels(session: AsyncSession, ttl: timedelta) -> int:
    cutoff = _utc_now() - ttl
    request = delete(ChannelDB).where(ChannelDB.last_viewed_at < cutoff)
    result = await session.execute(request)
    return result.rowcount or 0