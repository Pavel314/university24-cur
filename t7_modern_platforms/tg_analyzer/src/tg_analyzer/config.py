from datetime import timedelta
from os import environ
from functools import cached_property
from dataclasses import dataclass, field
import pprint
import tomllib
from dotenv import load_dotenv
from sqlalchemy.engine import URL
from pathlib import Path
from typing import Literal, assert_never

@dataclass(frozen=True)
class TgConfig:
    api_id: int= field(repr=False) #sensitive data
    api_hash: str = field(repr=False)
    session_path: str

@dataclass(frozen=True)
class DbConfig:
    user: str = field(repr=False)
    password: str = field(repr=False)
    host: str
    port: int
    name: str

    def get_url(self, is_async: bool = True) -> URL:
        return URL.create(
            drivername="postgresql"+("+asyncpg" if is_async else ""),
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.name,
        )

    @cached_property
    def url(self): return self.get_url(True)
    @cached_property
    def sync_url(self): return self.get_url(is_async=False)

@dataclass(frozen=True)
class SyncConfig:
    updated_ttl: timedelta
    last_viewed_ttl: timedelta
    hot_count: int
    cold_count: int
    max_channels: int


@dataclass(frozen=True)
class Config:
    mode:Literal["dev", "prod"]
    tg: TgConfig
    db: DbConfig
    sync: SyncConfig
    api_base_url: str

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=BASE_DIR / ".env")

def parse_mode(val:str) -> Literal["dev", "prod"]:
    val = val.strip().lower()
    match val:
        case "dev": return "dev"
        case "prod": return "prod"
        case _: raise ValueError(f"Unknown mode: {val}")

def parse_timedelta(value: str):
    def throw(): raise ValueError(f"Unparsable timedelta: {value}")
    s = value.strip().lower()
    count = int(s[:-1])
    if count<0: throw()
    unit = s[-1]

    match unit:
        case "m": return timedelta(minutes=count)
        case "h": return timedelta(hours=count)
        case "d": return timedelta(days=count)
        case _: throw()




def _load_toml(mode:Literal["dev", "prod"]):
    def merge_dict(base: dict, override: dict):
        for k, v in override.items():
            base[k] = merge_dict(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
        return base

    with open(BASE_DIR / "config.toml", "rb") as f:
        toml = tomllib.load(f)

    dev_dict = toml.pop("dev", {})
    match mode:
        case "prod": pass
        case "dev": merge_dict(toml, dev_dict)
        case _: assert_never(mode)
    return toml


_GET_ENV_WITHOUT_DEFAULT = object()
def _env(name: str, default=_GET_ENV_WITHOUT_DEFAULT):
    return environ[name] if default is _GET_ENV_WITHOUT_DEFAULT else environ.get(name, default)

def _create_config():
    mode = parse_mode(_env("APP_MODE"))
    toml = _load_toml(mode)

    toml_tg = toml["tg"]
    tg = TgConfig(
        api_id=int(_env("TG_API_ID")),
        api_hash=_env("TG_API_HASH"),
        session_path=str(BASE_DIR / toml_tg["session_path"]),
    )

    toml_db = toml["db"]
    db = DbConfig(
        user=_env("DB_USER"),
        password=_env("DB_PASSWORD"),
        host=_env("DB_HOST", toml_db["host"]),
        port=int(_env("DB_PORT", toml_db["port"])),
        name=_env("DB_NAME", toml_db["name"]),
    )

    toml_sync = toml["sync"]
    sync = SyncConfig(
        updated_ttl=parse_timedelta(toml_sync["updated_ttl"]),
        last_viewed_ttl=parse_timedelta(toml_sync["last_viewed_ttl"]),
        hot_count=int(toml_sync["hot_count"]),
        cold_count=int(toml_sync["cold_count"]),
        max_channels=int(toml_sync["max_channels"]),
    )

    conf = Config(
        mode=mode,
        tg=tg,
        db=db,
        sync=sync,
        api_base_url=_env("API_BASE_URL", toml["app"]["api_base_url"]),
    )
    print("Current config:\n"+pprint.pformat(conf))
    return conf
 
CONF = _create_config()

#cache_ttl 2 15 #hot_count 20 100 cold_count 100 1900 max_channels 100 1000 channel_ttl days=30 days=30