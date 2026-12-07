import re
import textwrap
from typing import Iterable, Mapping, NamedTuple
from collections import Counter
import pymorphy3
from collections.abc import Sequence
from tg_analyzer.dto import Lemma, ParsedTextDTO, PartOfSpeech
import emoji

class _NLPTables:
    STOP_POS: frozenset[str] = frozenset({
        "PREP",  # предлог (в, на, под)
        "CONJ",  # союз (и, а, но, что)
        "PRCL",  # частица (не, бы, же, ли)
        "INTJ",  # междометие (ах, ох, ну)
        "NPRO",  # местоимение-существительное (он, я, мы, кто, что)
    })

    PYMORPHY_TO_POS: dict[str, PartOfSpeech] = {
        "NOUN": PartOfSpeech.NOUN,
        "VERB": PartOfSpeech.VERB,
        "INFN": PartOfSpeech.VERB,
        "PRTF": PartOfSpeech.VERB,
        "PRTS": PartOfSpeech.VERB,
        "GRND": PartOfSpeech.VERB,
        "ADJF": PartOfSpeech.ADJECTIVE,
        "ADJS": PartOfSpeech.ADJECTIVE,
        "COMP": PartOfSpeech.ADJECTIVE,
        "ADVB": PartOfSpeech.ADVERB,
        "NUMR": PartOfSpeech.OTHER,
    }

    STOP_LEMMAS: frozenset[str] = frozenset({
        #===Местоименные прилагательные и числительные (tagged as ADJF/NUMR)===
        "это", "этот", "весь", "такой", "который", "мой", "твой", "свой",
        "наш", "ваш", "их", "самый", "сам", "один", "другой", "каждый",
        "любой", "некоторый", "какой", "чей", "никакой", "ничей",
        "много", "мало", "несколько",

        #===Вводные наречия и слова-паразиты (tagged as VERB/INFN/ADVB) ===
        "быть", "мочь", "стать", "являться", "казаться", "оказаться",
        "хотеть", "давать", "давай", "иметь", "сделать", "делать",
        "очень", "просто", "уже", "еще", "ещё", "тут", "там", "здесь",
        "сейчас", "сегодня", "вчера", "завтра", "потом", "затем", "теперь",
        "всегда", "никогда", "иногда", "часто", "редко", "почти", "совсем",
        "вообще", "кстати", "например", "поэтому", "также", "однако",

        #===TELEGRAM-SPECIFIC===
        "канал", "пост", "публикация", "ссылка", "источник", "автор",
        "подписаться", "подписываться", "читать", "смотреть", "узнать",
        "подробность", "подробнее", "комментарий", "реакция", "видео", "фото",
        
        #===Английский===
        "the", "and", "for", "with", "this", "that", "you", "are", "from", "have",
    })



class TextParser:
    class _TextEntities(NamedTuple):
        users: tuple[str, ...]
        urls: tuple[str, ...]
        hashtags: tuple[str, ...]
        emojis: Mapping[str, int]
    class _SimpleMetrics(NamedTuple):
        char_count: int
        word_count: int
        line_count: int
        paragraph_count: int
    class _NLPMetrics(NamedTuple):
        lemmas: tuple[Lemma, ...]
        lexical_diversity: float
        water_percentage: float

    _WORD_RE = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")

    @staticmethod
    def _extract_domain(url: str) -> str:
        RULES = ("://", -1),  ("/", 0), ("?", 0), ("#", 0), ("@", -1), (":", 0)
        WWW = "www."
        for sep, ind in RULES:
            url = url.split(sep, maxsplit=1)[ind]
        url = url[len(WWW):] if url[:len(WWW)].lower() == WWW else url
        return url if "." in url else ""
    
    @staticmethod
    def _extract_clean_text(text: str, entities: Iterable[str]):
        # Remove longest first (to avoid partial matches like @user in @user_name) and replace with space to prevent word merging
        for entity in sorted(entities, key=len, reverse=True):
            text = text.replace(entity, " ")
        return text

    @classmethod
    def _extract_words(cls, text: str): return cls._WORD_RE.findall(text)

    @staticmethod
    def _extract_emojis(text: str) -> dict[str, int]:
        return dict(Counter(item["emoji"] for item in emoji.emoji_list(text)))

    @classmethod
    def _build_preview(cls, text:str, preview_width:int, placeholder="..."): 
        return textwrap.shorten(text, width=preview_width+len(placeholder), placeholder=placeholder)

    @classmethod
    def _build_entities(cls, clean_text:str, users: Sequence[str], urls: Sequence[str], hashtags: Sequence[str]):
        ordered_set = lambda items: tuple(dict.fromkeys(items))
        ret_users = ordered_set(user.lower() for user in users if user)
        ret_hashtags = ordered_set(tag.lower() for tag in hashtags if tag)
        ret_urls = ordered_set(domain for url in urls if url and (domain := cls._extract_domain(url.lower())))
        return cls._TextEntities(users=ret_users, urls=ret_urls, hashtags=ret_hashtags, emojis=cls._extract_emojis(clean_text))

    @classmethod
    def _build_simple_metrics(cls, text:str, words_count: int):
        line_count = 0
        paragraph_count = 0
        in_paragraph = False

        for line in text.splitlines():
            if line.strip():
                line_count += 1
                if not in_paragraph:
                    paragraph_count += 1
                    in_paragraph = True
            else:
                in_paragraph = False

        return cls._SimpleMetrics(
            char_count=len(text),
            word_count=words_count,
            line_count=line_count,
            paragraph_count=paragraph_count
        )

    @classmethod
    def _build_nlp_metrics(cls, morph_analyzer:pymorphy3.MorphAnalyzer, words: Sequence[str], min_word_length: int = 3):
        if not words:
            return cls._NLPMetrics(lemmas=(), lexical_diversity=0.0, water_percentage=0.0)

        lemmas: list[Lemma] = []
        stop_count = 0

        for word in words:
            #TODO lru cache for morph_analyzer.parse
            parses = morph_analyzer.parse(word)
            if not parses: continue
            parsed = parses[0]
            pos_tag = parsed.tag.POS
            normal_form = parsed.normal_form

            if pos_tag in _NLPTables.STOP_POS or normal_form in _NLPTables.STOP_LEMMAS or len(normal_form) < min_word_length:
                stop_count += 1
            else:
                mapped_pos = _NLPTables.PYMORPHY_TO_POS.get(pos_tag or "", PartOfSpeech.OTHER)
                lemmas.append(Lemma(normal_form, mapped_pos))

        ttr = len({item.word for item in lemmas}) / len(lemmas) if lemmas else 0.0
        water_pct = stop_count / len(words) * 100
        #TODO lexical_diversity water_percentage: [0...1] vs [0...100%]
        return cls._NLPMetrics(lemmas=tuple(lemmas), lexical_diversity=ttr, water_percentage=water_pct)

    def __init__(self, preview_width: int = 128):
        self._morph_analyzer = pymorphy3.MorphAnalyzer()
        self._preview_width = preview_width

    def parse(self, text: str, users:Sequence[str], urls:Sequence[str], hashtags:Sequence[str]):
        clean_text = self._extract_clean_text(text, (*urls, *users, *hashtags))
        words = self._extract_words(clean_text.lower())

        preview = self._build_preview(text, self._preview_width)
        entities = self._build_entities(clean_text, users, urls, hashtags)
        simple = self._build_simple_metrics(text, len(words))
        nlp = self._build_nlp_metrics(self._morph_analyzer, words)

        return ParsedTextDTO(
            preview_text=preview,
            users=entities.users,
            urls=entities.urls,
            hashtags=entities.hashtags,
            emojis=entities.emojis,
            char_count=simple.char_count,
            word_count=simple.word_count,
            line_count=simple.line_count,
            paragraph_count=simple.paragraph_count,
            lemmas=nlp.lemmas,
            lexical_diversity=nlp.lexical_diversity,
            water_percentage=nlp.water_percentage,
        )