"""首发阅读语言与保守的同语言跳过规则，不作为通用语言识别器。"""

import re
from typing import Literal

UILanguageCode = Literal["zh-CN", "en"]
LanguageCode = str

_NAMES = {
    "zh": "中文",
    "zh-CN": "简体中文",
    "zh-TW": "繁體中文",
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "pt-BR": "Brazilian Portuguese",
    "ar": "Arabic",
    "it": "Italian",
    "ru": "Russian",
    "hi": "Hindi",
}
_TAG = re.compile(
    r"(?P<language>[a-z]{2,3}(?:-[a-z]{3}){0,3}|[a-z]{4,8})"
    r"(?P<script>-[a-z]{4})?(?P<region>-(?:[a-z]{2}|[0-9]{3}))?"
    r"(?P<variants>(?:-(?:[a-z0-9]{5,8}|[0-9][a-z0-9]{3}))*)"
    r"(?P<extensions>(?:-[0-9a-wy-z](?:-[a-z0-9]{2,8})+)*)"
    r"(?:-x(?:-[a-z0-9]{1,8})+)?",
    re.ASCII,
)
_PRIVATE = re.compile(r"x(?:-[a-z0-9]{1,8})+")
_GRANDFATHERED = {
    "art-lojban",
    "cel-gaulish",
    "en-gb-oed",
    "i-ami",
    "i-bnn",
    "i-default",
    "i-enochian",
    "i-hak",
    "i-klingon",
    "i-lux",
    "i-mingo",
    "i-navajo",
    "i-pwn",
    "i-tao",
    "i-tay",
    "i-tsu",
    "no-bok",
    "no-nyn",
    "sgn-be-fr",
    "sgn-be-nl",
    "sgn-ch-de",
    "zh-guoyu",
    "zh-hakka",
    "zh-min",
    "zh-min-nan",
    "zh-xiang",
}
_HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f]")
_KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")
_WORDS = re.compile(r"[a-zA-Z]+(?:'[a-zA-Z]+)?")
_ENGLISH_FUNCTION_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "both",
        "but",
        "by",
        "can",
        "could",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "might",
        "must",
        "not",
        "of",
        "on",
        "only",
        "or",
        "our",
        "should",
        "such",
        "than",
        "that",
        "the",
        "their",
        "then",
        "these",
        "they",
        "this",
        "those",
        "to",
        "was",
        "we",
        "were",
        "when",
        "where",
        "which",
        "with",
        "without",
        "would",
    ]
)


def normalize_language_tag(code: str) -> str:
    if not code.isascii():
        raise ValueError("language_reading_invalid")
    tag = code.lower()
    if tag in _GRANDFATHERED or _PRIVATE.fullmatch(tag):
        return tag
    match = _TAG.fullmatch(tag)
    if match is None:
        raise ValueError("language_reading_invalid")
    variants = match["variants"].split("-")[1:]
    singletons = [part for part in match["extensions"].split("-") if len(part) == 1]
    if len(set(variants)) != len(variants) or len(set(singletons)) != len(singletons):
        raise ValueError("language_reading_invalid")
    script, region = match["script"] or "", match["region"] or ""
    prefix = match["language"] + script.title() + region.upper()
    return prefix + tag[len(prefix) :]


def is_valid_language_tag(code: object) -> bool:
    if not isinstance(code, str):
        return False
    try:
        normalize_language_tag(code)
    except ValueError:
        return False
    return True


def language_name(code: str) -> str:
    tag = normalize_language_tag(code)
    return _NAMES.get(tag, tag)


def source_language(text: str) -> LanguageCode | None:
    """只跳过有明确中英文信号的正文；混合文字、短语和其他语言保留翻译入口。"""
    if _KANA.search(text):
        return None
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return None
    han = [char for char in letters if _HAN.fullmatch(char)]
    if han:
        return "zh-CN" if len(han) >= 2 and len(han) == len(letters) else None
    if any(not char.isascii() for char in letters):
        return None  # 带重音的拉丁文字、希腊字母等都不能按英文跳过
    words = _WORDS.findall(text.lower())
    hints = set(words) & _ENGLISH_FUNCTION_WORDS
    if len(words) >= 3 and (len(hints) >= 2 or (words[0] == "abstract" and "of" in hints)):
        return "en"
    return None


def needs_translation(text: str, target: LanguageCode) -> bool:
    return source_language(text) != normalize_language_tag(target)
