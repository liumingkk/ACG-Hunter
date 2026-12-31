"""Per-user configuration, with no implicit reads from a checkout."""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


def data_dir():
    if "ACGH_HOME" in os.environ:
        path = Path(os.environ["ACGH_HOME"]).expanduser()
        if not path.is_absolute():
            raise ValueError("ACGH_HOME must be absolute")
        return path
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "WorkBuddy/acg-hunter"
    return Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "acg-hunter"


@dataclass(frozen=True)
class Settings:
    proxy: str = "system"
    vault: bool = True
    limit: int = 5

    def mode(self):
        return self.proxy if self.proxy in ("direct", "system") else "proxy"


def config_path():
    return Path(os.environ.get("ACGH_CONFIG") or data_dir() / "config.toml")


def workbuddy_proxy():
    """Resolve inherited WorkBuddy loopback proxies before the first request, without probing."""
    from subprocess import SubprocessError
    from urllib import request

    from acg_hunter.proxy.vpn_status import local_status

    inherited = request.getproxies_environment()
    affected = [k for k in ("http", "https", "all") if k in inherited]
    if not affected:
        return
    try:
        # A WorkBuddy task may receive a fresh port each time. Never replace a
        # remote, credentialed, split or explicitly configured route.
        ports = set()
        for key in affected:
            value = inherited[key]
            parsed = urlsplit(value)
            if (
                parsed.scheme != "http"
                or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
                or not parsed.port
                or parsed.username is not None
                or parsed.path not in ("", "/")
                or parsed.query
                or parsed.fragment
                or not value.isprintable()
            ):
                return
            ports.add(parsed.port)
        if len(ports) != 1 or (4818 not in ports and not {"http", "https"}.issubset(affected)):
            return
        system = request.getproxies_registry()
        proxy = system.get("https")
        if not proxy or system.get("http") != proxy:
            return
        state = local_status()
        if state["proxy_owned_by_core"] and state["proxy_http"] == proxy:
            for key in affected:
                os.environ[key + "_proxy"] = proxy
    except (OSError, SubprocessError, ValueError, KeyError):
        return


def settings(*, workbuddy=False):
    path = config_path()
    raw = tomllib.loads(path.read_text("utf-8-sig")) if path.is_file() else {}
    if raw.keys() - {"proxy", "vault", "limit"}:
        raise ValueError("Unsupported config key. Do not put secrets in config.toml")
    if "ACGH_PROXY" in os.environ:
        raw["proxy"] = os.environ["ACGH_PROXY"]
    if "ACGH_VAULT" in os.environ:
        if os.environ["ACGH_VAULT"] not in ("0", "1"):
            raise ValueError("ACGH_VAULT must be 0 or 1")
        raw["vault"] = os.environ["ACGH_VAULT"] == "1"
    cfg = validate(raw)
    if workbuddy and os.name == "nt" and "proxy" not in raw:
        workbuddy_proxy()
    return cfg


def validate(raw):
    if not isinstance(raw, dict) or raw.keys() - {"proxy", "vault", "limit"}:
        raise ValueError("Unsupported configuration")
    cfg = Settings(**raw)
    if (
        type(cfg.limit) is not int
        or not 1 <= cfg.limit <= 10
        or type(cfg.vault) is not bool
        or not isinstance(cfg.proxy, str)
    ):
        raise ValueError("Expected limit 1..10, vault boolean, proxy string")
    if cfg.mode() == "proxy":
        p = urlsplit(cfg.proxy)
        if (
            p.scheme != "http"
            or len(cfg.proxy) > 1024
            or not cfg.proxy.isprintable()
            or any(c.isspace() for c in cfg.proxy)
            or not p.hostname
            or p.username is not None
            or not p.port
            or p.query
            or p.fragment
            or p.path
        ):
            raise ValueError("Expected system, direct or http://host:port without credentials")
    return cfg


def configure_network(cfg):
    """CLI process only. No changes to the OS or parent environment."""
    if cfg.mode() == "system":
        return
    for k in list(os.environ):
        if k.lower() in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
            del os.environ[k]
    if cfg.mode() == "direct":
        os.environ["no_proxy"] = "*"
    else:
        os.environ.update(
            http_proxy=cfg.proxy, https_proxy=cfg.proxy, no_proxy="127.0.0.1,localhost,::1"
        )
