from collections import Counter
from collections.abc import Sequence
from dataclasses import replace as dataclass_replace
from datetime import datetime, timezone, tzinfo
from operator import itemgetter
from typing import Iterable, NamedTuple
import warnings

from tg_analyzer.dto import ParsedTextDTO, PartOfSpeech, PostDTO, ChannelDTO, ChannelAnalyticsDTO, ChannelNotFoundError, PostMetricsDTO, PostType
from tg_analyzer import db
from tg_analyzer.db import tables
from tg_analyzer.db import crud
from tg_analyzer.db.connection import DBManager
from tg_analyzer.db.tables import PostDB
from tg_analyzer.db.tables import ChannelDB

from tg_analyzer import tfidf

class ChannelData(NamedTuple):
    channel: ChannelDTO
    posts: tuple[PostDTO, ...]

class ChannelDataProvider:
    def __init__(self, db_manager: DBManager, limit: int | None = None):
        self.db = db_manager
        self.limit = limit

    @staticmethod
    def db_post_to_dto(p:PostDB):
        return PostDTO(
            tg_post_id=p.tg_post_id,
            tg_grouped_id=p.tg_grouped_id,
            post_type=p.post_type,
            text=p.post_text,
            parsed_text=p.post_data.parsed_text, 
            metrics=p.post_data.metrics,
            published_at=p.published_at,
            edited_at=p.edited_at)
    
    @staticmethod
    def db_channel_to_dto(c:ChannelDB):
        return ChannelDTO(
            tg_id=c.tg_id,
            usernames=tuple(c.usernames),
            title=c.title,
            subscribers_count=c.subscribers_count)

    async def get_channel(self, username: str|int):
        async with self.db.session() as session:
            db_channel = await crud.get_channel_by_tgid_or_username(session, username)
            if db_channel is None: raise ChannelNotFoundError(f"Channel: {username} not found in DB.")
            await crud.update_last_viewed_at(session, db_channel.id)

            db_posts = await crud.get_channel_posts(session, db_channel.id, limit=self.limit)
            channel = self.db_channel_to_dto(db_channel)
            posts = tuple(self.db_post_to_dto(post) for post in db_posts)

            await session.commit() #Since update_last_viewed_at was called
            return ChannelData(channel, posts)


class AnalyticsService:
    class _ChannelGenericInfo(NamedTuple):
        tg_id: int
        usernames: tuple[str, ...]
        title: str
        subscribers_count: int
        posts_count: int
        raw_posts_count:int
    class _PostAudienceStats(NamedTuple):
        avg_views: float
        read_percent: float
        interaction_percent: float
        top_reactions: dict[str, int]
        top_posts: list[PostDTO]
    class _PostNlpStats(NamedTuple):
        avg_words_count:float
        avg_water_percentage: float
        avg_lexical_diversity: float
        pos_distrib: dict[PartOfSpeech, int]
        top_keywords: dict[str, float]
    class _PostContentStats(NamedTuple):
        post_types_count: dict[PostType, int]
        top_hashtags: dict[str, int]
        top_emojis: dict[str, int]
        top_users: dict[str, int]
        top_urls: dict[str, int]
    class _PostActivityStats(NamedTuple):
        minmax_date:tuple[datetime, datetime]
        posts_per_day: float
        edited_posts_count:int
        deleted_posts_count:int
        heatmap_matrix: list[list[int]]

    @staticmethod
    def get_percent(part: float, total: float, if_zero:float = 0.0):
        return (part / total) * 100 if total > 0 else if_zero
    
    @classmethod
    def get_erv_popularity(cls, post:PostDTO):
        return cls.get_percent((sum(post.metrics.reactions.values()) + post.metrics.comments_count * 2 + post.metrics.forwards * 4), post.metrics.views)

    def __init__(self, data_provider:ChannelDataProvider):
        self.data_provider = data_provider

    @staticmethod
    def _normalize(data: ChannelData, tz: tzinfo):
        norm_posts = tuple(
            dataclass_replace(
                post, 
                published_at=post.published_at.astimezone(tz), 
                edited_at=post.edited_at.astimezone(tz) if post.edited_at is not None else None,
            )
            for post in data.posts
        )
        return ChannelData(channel=data.channel, posts=norm_posts)

    @staticmethod
    def _merge_albums(posts: Sequence[PostDTO]) -> tuple[PostDTO, ...]:
        def merge_parsed_text(a: ParsedTextDTO, b: ParsedTextDTO):
            if a.char_count == 0: return b
            if b.char_count == 0: return a
            warnings.warn("Multiple captions found. Keeping the first one.", RuntimeWarning, stacklevel=2)
            return a

        def merge_metrics(a: PostMetricsDTO, b: PostMetricsDTO) -> PostMetricsDTO:
            return PostMetricsDTO(
                views=max(a.views, b.views),
                forwards=max(a.forwards, b.forwards),
                comments_count=max(a.comments_count, b.comments_count),
                reactions={k: a.reactions.get(k, 0) + b.reactions.get(k, 0) for k in a.reactions.keys() | b.reactions.keys()},
            )

        def merge(a: PostDTO, b: PostDTO) -> PostDTO:
            head, tail = (a, b) if a.tg_post_id < b.tg_post_id else (b, a)
            edited_dates = [d for d in (head.edited_at, tail.edited_at) if d is not None]

            return PostDTO(
                tg_post_id=head.tg_post_id,
                tg_grouped_id=head.tg_grouped_id,
                post_type=head.post_type if head.post_type == tail.post_type else PostType.MEDIA,
                text="\n".join(filter(None, (head.text, tail.text))) or None,
                parsed_text=merge_parsed_text(head.parsed_text, tail.parsed_text),
                metrics=merge_metrics(head.metrics, tail.metrics),
                published_at=min(head.published_at, tail.published_at),
                edited_at=max(edited_dates) if edited_dates else None,
            )

        merged: list[PostDTO] = []
        merge_indices: dict[int, int] = {}

        for post in posts:
            gid = post.tg_grouped_id
            if gid is None:
                merged.append(post)
            elif gid in merge_indices:
                ind = merge_indices[gid]
                merged[ind] = merge(merged[ind], post)
            else:
                merge_indices[gid] = len(merged)
                merged.append(post)

        return tuple(merged)


    @staticmethod
    def _get_tfidf_keywords(posts: Iterable[PostDTO], count: int) :
        if not posts: return {}
        target_pos = {PartOfSpeech.NOUN, PartOfSpeech.OTHER}
        docs = []
        for p in posts:
            doc_words = [lemma.word for lemma in p.parsed_text.lemmas if lemma.pos in target_pos]
            if doc_words: docs.append(doc_words)

        min_df = 2 if len(docs) >= 5 else 1
        scores = tfidf.compute_tfidf(docs, min_df=min_df)
        top_items = sorted(scores.items(), key=itemgetter(1), reverse=True)[:count]
        return dict(top_items)

    @classmethod
    def _build_channel_info(cls, channel:ChannelDTO, posts_count:int, raw_posts_count:int):
        return cls._ChannelGenericInfo(
            tg_id = channel.tg_id,
            usernames = channel.usernames,
            title = channel.title,
            subscribers_count = channel.subscribers_count,
            posts_count = posts_count,
            raw_posts_count = raw_posts_count
        )

    @classmethod
    def _build_audience(cls, channel:ChannelDTO, posts: Sequence[PostDTO], top_reactions:int = 50, top_posts:int = 10):
        total_views = 0
        total_interactions = 0
        reactions_counter = Counter()

        for post in posts:
            m = post.metrics
            total_views += m.views
            total_interactions += m.forwards + m.comments_count + sum(m.reactions.values())
            reactions_counter.update(m.reactions)

        avg_views = total_views / len(posts)

        return cls._PostAudienceStats(
            avg_views=avg_views,
            read_percent=cls.get_percent(avg_views, channel.subscribers_count),
            interaction_percent=cls.get_percent(total_interactions, total_views),
            top_reactions=dict(reactions_counter.most_common(top_reactions)),
            top_posts = sorted(posts, key=cls.get_erv_popularity, reverse=True)[:top_posts]
        )

    @classmethod
    def _build_nlp(cls, posts: Iterable[PostDTO], top_keywords:int=15):
        words_count = 0
        water_sum = 0.0
        diversity_sum = 0.0
        words_posts_count = 0

        pos_counter: Counter[PartOfSpeech] = Counter()

        for post in posts:
            pt = post.parsed_text

            if pt.word_count > 0:
                words_count += pt.word_count
                water_sum += pt.water_percentage
                diversity_sum += pt.lexical_diversity
                words_posts_count += 1

            for lemma in pt.lemmas:
                pos_counter[lemma.pos] += 1

        avg_words_count=words_count / words_posts_count if words_posts_count>0 else 0
        avg_water = cls.get_percent(water_sum / 100.0, words_posts_count)
        avg_diversity = cls.get_percent(diversity_sum, words_posts_count)
        keywords = cls._get_tfidf_keywords(posts, count=top_keywords)

        return cls._PostNlpStats(
            avg_words_count=avg_words_count,
            avg_water_percentage=avg_water,
            avg_lexical_diversity=avg_diversity,
            pos_distrib=dict(pos_counter),
            top_keywords=keywords,
        )

    @classmethod
    def _build_content(cls, posts: Sequence[PostDTO], top: int = 15):
        post_types_counter: Counter[PostType] = Counter()
        hashtags = Counter()
        users = Counter()
        urls = Counter()
        emojis = Counter()
        for p in posts:
            post_types_counter[p.post_type] += 1
            pt = p.parsed_text
            hashtags.update(pt.hashtags)
            users.update(pt.users)
            urls.update(pt.urls)
            emojis.update(pt.emojis)
        return cls._PostContentStats(
            post_types_count=dict(post_types_counter),
            top_hashtags= dict(hashtags.most_common(top)),
            top_emojis= dict(emojis.most_common(top)),
            top_users= dict(users.most_common(top)),
            top_urls= dict(urls.most_common(top)),
        )
    
    @classmethod
    def _get_deleted_posts_count(cls, raw_posts: Sequence[PostDTO]):
        min_id = max_id = raw_posts[0].tg_post_id
        for post in raw_posts:
            post_id = post.tg_post_id
            if post_id < min_id: min_id = post_id
            elif post_id > max_id: max_id = post_id
        return max(0, max_id - min_id + 1 - len(raw_posts))
        

    @classmethod
    def _build_activity(cls,  posts: Sequence[PostDTO], deleted_count:int):
        min_date = max_date = posts[0].published_at
        edited_count = 0
        matrix = [[0] * 24 for _ in range(7)]

        for post in posts:
            date = post.published_at
            if date < min_date: min_date = date
            elif date > max_date: max_date = date
            if post.edited_at is not None:
                edited_count += 1
            matrix[date.weekday()][date.hour] += 1

        days_delta = max((max_date - min_date).days, 1)
        posts_per_day = len(posts) / days_delta

        return cls._PostActivityStats(
            minmax_date=(min_date, max_date),
            posts_per_day=posts_per_day,
            edited_posts_count=edited_count,
            deleted_posts_count=deleted_count,
            heatmap_matrix=matrix,
        )    
    
    async def get_report(self, username: str|int, tz: tzinfo):
        channel_data = await self.data_provider.get_channel(username)
        if not channel_data.posts: return ChannelAnalyticsDTO.create_without_posts(channel_data.channel)

        channel, raw_posts = self._normalize(channel_data, tz)
        posts = self._merge_albums(raw_posts)

        info = self._build_channel_info(channel, len(posts), len(raw_posts))
        audience = self._build_audience(channel, posts)
        nlp = self._build_nlp(posts)
        content = self._build_content(posts)
        activity = self._build_activity(posts, self._get_deleted_posts_count(raw_posts))
        
        return ChannelAnalyticsDTO(
            tg_id = info.tg_id,
            usernames = info.usernames,
            title = info.title,
            subscribers_count = info.subscribers_count,
            posts_count = info.posts_count,
            raw_posts_count = info.raw_posts_count,

            avg_views=audience.avg_views,
            read_percent=audience.read_percent,
            interaction_percent=audience.interaction_percent,
            top_reactions=audience.top_reactions,
            top_posts=audience.top_posts,

            avg_words_count=nlp.avg_words_count,
            avg_water_percentage=nlp.avg_water_percentage,
            avg_lexical_diversity=nlp.avg_lexical_diversity,
            pos_distrib=nlp.pos_distrib,
            top_keywords=nlp.top_keywords,

            post_types_count=content.post_types_count,
            top_hashtags=content.top_hashtags,
            top_emojis=content.top_emojis,
            top_users=content.top_users,
            top_urls=content.top_urls,

            minmax_date=activity.minmax_date,
            posts_per_day = activity.posts_per_day,
            edited_posts_count = activity.edited_posts_count,
            deleted_posts_count = activity.deleted_posts_count,
            heatmap_matrix = activity.heatmap_matrix,
        )