from dataclasses import dataclass, field, asdict
from datetime import datetime
import enum
from typing import Mapping, NamedTuple

class ChannelNotFoundError(Exception):
    def __init__(self, username: str | int, message: str|None = None):
        self.username = str(username)
        super().__init__(message or f"Channel {username} not found")

    @classmethod
    def _get_type_name(cls): return cls.__name__

    def to_dict(self): return {"type": self._get_type_name(), "username": self.username, "message": str(self)}
    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or data.get("type") != cls._get_type_name():
            return None
        return cls(data["username"], data["message"])

class PostType(enum.StrEnum):
    TEXT = enum.auto()
    PHOTO = enum.auto()
    MEDIA = enum.auto()
    OTHER = enum.auto()

class PartOfSpeech(enum.StrEnum):
    NOUN = enum.auto()       # Существительные (о чем пишут)
    VERB = enum.auto()       # Глаголы, инфинитивы, причастия, деепричастия (действия)
    ADJECTIVE = enum.auto()  # Прилагательные и компаративы (описания и оценки)
    ADVERB = enum.auto()     # Наречия (усилители и обстоятельства)
    OTHER = enum.auto()      # Латиница, сленг, числительные

@dataclass(frozen=True, slots=True)
class ChannelDTO:
    tg_id: int
    usernames: list[str] #TODO tuple, not list #DB username should be in lowercase, without leading @
    title: str
    subscribers_count: int

# NamedTuple is preferred over dataclass for a more compact JSON representation
class Lemma(NamedTuple):
    word: str
    pos: PartOfSpeech

@dataclass(frozen=True, slots=True)
class ParsedTextDTO:
    preview_text: str # Truncated text(e.g. first 128 chars) #TODO Obsoleted, should be deleted
    #===ENTITIES===
    users: tuple[str, ...] #Unique only, lowercase (e.g. "@user")
    urls: tuple[str, ...] #Unique only, domain without www (e.g. "example.com")
    hashtags: tuple[str, ...] #Unique only, lowercase (e.g. "#python")
    emojis: Mapping[str, int]
    #===SCALAR METRICS===
    char_count: int
    word_count: int
    line_count: int
    paragraph_count: int
    #===NLP METRICS===
    lemmas: tuple[Lemma, ...]
    lexical_diversity: float
    water_percentage: float


@dataclass(frozen=True, slots=True)
class PostMetricsDTO:
    views: int
    forwards: int
    comments_count: int
    reactions: dict[str, int]

@dataclass(frozen=True, slots=True)
class PostDTO:
    tg_post_id: int
    tg_grouped_id: int | None
    post_type:PostType
    text: str | None
    parsed_text:ParsedTextDTO
    metrics:PostMetricsDTO
    published_at: datetime
    edited_at: datetime | None
    def __post_init__(self): #TODO it's hack
        if not isinstance(self.post_type, PostType):
            object.__setattr__(self, "post_type", PostType(self.post_type))

@dataclass(frozen=True, slots=True)
class ChannelAnalyticsDTO:
    #===Generic Info===
    tg_id: int
    usernames: tuple[str, ...]
    title: str
    subscribers_count: int
    posts_count: int
    raw_posts_count: int

    #===Audience===
    avg_views: float
    read_percent: float
    interaction_percent: float
    top_reactions: dict[str, int]
    top_posts: list[PostDTO]
    
    #===NLP===
    avg_words_count:float
    avg_water_percentage: float
    avg_lexical_diversity: float
    pos_distrib: dict[PartOfSpeech, int]
    top_keywords: dict[str, float]

    #===Content===
    post_types_count: dict[PostType, int]
    top_hashtags: dict[str, int]
    top_emojis: dict[str, int]
    top_users: dict[str, int]
    top_urls: dict[str, int]

    #===Activity===
    minmax_date:tuple[datetime,datetime]|None
    posts_per_day: float
    edited_posts_count:int
    deleted_posts_count:int
    heatmap_matrix: list[list[int]]

    @classmethod
    def create_without_posts(cls, channel: ChannelDTO):
        return cls(
            tg_id=channel.tg_id,
            usernames=tuple(channel.usernames),
            title=channel.title,
            subscribers_count=channel.subscribers_count,
            posts_count=0,
            raw_posts_count =0,

            avg_views=0.0,
            read_percent=0.0,
            interaction_percent=0.0,
            top_reactions= {},
            top_posts = [],

            avg_words_count = 0.0,
            avg_water_percentage=0.0,
            avg_lexical_diversity=0.0,
            pos_distrib={},
            top_keywords={},

            post_types_count={},
            top_hashtags={},
            top_emojis={},
            top_users={},
            top_urls={},

            minmax_date = None,
            posts_per_day = 0.0,
            edited_posts_count = 0,
            deleted_posts_count = 0,
            heatmap_matrix = [],
        )
    
    