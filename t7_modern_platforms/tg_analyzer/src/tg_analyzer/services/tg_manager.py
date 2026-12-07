from dataclasses import dataclass
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from telethon import TelegramClient
from telethon.errors import ChannelPrivateError, UsernameInvalidError, UsernameNotOccupiedError, SessionPasswordNeededError
from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.types import Channel as TgChannel
from telethon.tl.types import Message, Username, User, ReactionEmoji, MessageMediaPhoto, MessageMediaDocument, MessageEntityTextUrl, MessageEntityUrl, MessageEntityHashtag, MessageEntityMention

from tg_analyzer.services.text_parser import TextParser

from ..dto import ChannelDTO, PostDTO, PostType, PostMetricsDTO, ParsedTextDTO, ChannelNotFoundError
from ..import text_utils




@dataclass(frozen=True)
class TGAuthResult:
    user_id: int
    first_name: str | None
    last_name: str | None
    username: str | None
    @classmethod
    def from_tg(cls, user: User):
        return cls(user.id, user.first_name, user.last_name, user.username)

class TgManager:
    @staticmethod
    def _get_post_type(msg: Message):
        if msg.media is None: return PostType.TEXT
        if isinstance(msg.media, MessageMediaPhoto): return PostType.PHOTO
        if isinstance(msg.media, MessageMediaDocument): return PostType.MEDIA
        return PostType.OTHER

    @staticmethod
    def _get_active_usernames(username:str | None, usernames:list[Username]|None):
        from ..text_utils import telethon_norm_username as norm
        result: list[str] = []
        if username: result.append(norm(username))
        if usernames: result.extend(name for u in usernames if u.active and u.username and (name := norm(u.username)) not in result)
        return result

    @staticmethod
    def _build_reactions(msg: Message):
        if not msg.reactions: return {}
        reactions: dict[str, int] = {}
        for r in msg.reactions.results:
            if isinstance(r.reaction, ReactionEmoji):
                reactions[r.reaction.emoticon] = r.count
            else:
                reactions["custom"] = reactions.get("custom", 0) + r.count
        return reactions
    
    @classmethod
    def _build_metrics(cls, msg:Message):
        return PostMetricsDTO(
                views=msg.views or 0,
                forwards=msg.forwards or 0,
                comments_count=msg.replies.replies if msg.replies else 0,
                reactions=cls._build_reactions(msg))

    @classmethod
    def _build_parsed_text(cls, text_parser: TextParser, msg: Message) -> ParsedTextDTO:
        hashtags: list[str] = []
        users: list[str] = []
        urls: list[str] = []

        for entity, entity_text in msg.get_entities_text():
            if isinstance(entity, MessageEntityHashtag):
                hashtags.append(entity_text)
            elif isinstance(entity, MessageEntityTextUrl) and entity.url:
                urls.append(entity.url)
            elif isinstance(entity, MessageEntityUrl):
                urls.append(entity_text)
            elif isinstance(entity, MessageEntityMention):
                users.append(entity_text)

        return text_parser.parse(text=msg.raw_text, users=users, urls=urls, hashtags=hashtags)


    def __init__(self, text_parser:TextParser, session_path: str | Path, api_id: int, api_hash: str):
        session_path = Path(session_path)
        session_path.parent.mkdir(parents=True, exist_ok=True)
        self.text_parser = text_parser
        self.client = TelegramClient(session_path, api_id, api_hash)

    @asynccontextmanager
    async def lifespan(self):
        await self.client.connect()
        try:
            if not await self.client.is_user_authorized():
                raise RuntimeError("Telethon session is not authorized!")            
            yield
        finally:
            await self.client.disconnect()

    async def resolve_name(self, tgid_or_username: int | str) -> TgChannel:
        try:
            channel = await self.client.get_entity(tgid_or_username)
        except (ValueError, UsernameInvalidError, UsernameNotOccupiedError, ChannelPrivateError) as e:
            raise ChannelNotFoundError(tgid_or_username, f"Channel: {tgid_or_username} is unavailable or does not exist.") from e

        if not isinstance(channel, TgChannel) or not channel.broadcast:
            raise ChannelNotFoundError(tgid_or_username, f"Entity: {tgid_or_username} is not a public Telegram channel.")
        return channel


    async def fetch_channel(self, channel:TgChannel) -> ChannelDTO:
        full_channel = await self.client(GetFullChannelRequest(channel=channel))
        return ChannelDTO(
            tg_id=channel.id,
            usernames=self._get_active_usernames(channel.username, channel.usernames),
            title=channel.title,
            subscribers_count=full_channel.full_chat.participants_count or 0,
        )

    async def fetch_posts(self, channel: TgChannel, limit: int) -> list[PostDTO]:
        posts: list[PostDTO] = []

        async for msg in self.client.iter_messages(channel, limit=limit):
            if not isinstance(msg, Message):
                continue
            if msg.action is not None:
                continue

            post = PostDTO(
                tg_post_id=msg.id,
                tg_grouped_id=msg.grouped_id,
                post_type=self._get_post_type(msg),
                text=msg.message or None,
                parsed_text=self._build_parsed_text(self.text_parser, msg),
                metrics=self._build_metrics(msg),
                published_at=msg.date,
                edited_at=msg.edit_date,
            )
            posts.append(post)
            
        return posts

    async def auth(self):
        async with self.client:
            return TGAuthResult.from_tg(await self.client.get_me())

    async def auth_qr(self):
        from qrcode import QRCode
        await self.client.connect()
        try:
            if not await self.client.is_user_authorized():
                qr_login = await self.client.qr_login()
                qr = QRCode(border=1)
                qr.add_data(qr_login.url)
                qr.print_ascii(invert=True)
                try:
                    await qr_login.wait()
                except SessionPasswordNeededError:
                    pwd = input("Please enter your password: ")
                    await self.client.sign_in(password=pwd)
            return TGAuthResult.from_tg(await self.client.get_me())
        finally:
            await self.client.disconnect()