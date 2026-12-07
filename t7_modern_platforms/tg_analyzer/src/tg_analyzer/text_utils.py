import re

#Base on parse_username from https://github.com/LonamiWebs/Telethon/blob/dab6bc4d4fc0c7815f6f19c6f643d9f75d2d930c/telethon/utils.py#L927
_PREFIX_RE = re.compile(r"^(?:@|(?:https?://)?(?:www\.)?(?:telegram\.(?:me|dog)|t\.me)/(?:s/)?@?)")
_VALID_USERNAME_RE = re.compile(r"^[a-z](?:(?!__)\w){1,30}[a-z\d]$", re.ASCII)
_VALID_USERNAME_INT_RE = re.compile(r"^(?:-100)?([1-9]\d{4,15})$")
_RESERVED_WORDS = frozenset({"joinchat", "addstickers", "proxy", "share", "iv", "login", "setlanguage", "bg", "theme"})

def parse_username(username:str | int) -> str | int | None:
    username = str(username).lower().strip()
    if m := _PREFIX_RE.match(username):
        username = username[m.end():]  
    for sep in ("/", "?", "#"):
        username = username.split(sep, maxsplit=1)[0]
    if username in _RESERVED_WORDS:
        return None
    if _VALID_USERNAME_RE.match(username):
        return username
    if m_int := _VALID_USERNAME_INT_RE.match(username):
        return int(m_int.group(1))
    return None  


def telethon_norm_username(username:str):
    return username.strip().removeprefix("@").lower()