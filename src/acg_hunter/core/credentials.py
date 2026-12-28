"""The previous WorkBuddy vault IDs are retained so no credential export is needed."""

import ctypes as c
import os

from .config import settings

ENV = {"Bangumi": "BANGUMI_ACCESS_TOKEN", "Pixiv": "PIXIV_PHPSESSID", "Serper": "ACG_SERPER_API_KEY"}


def target(name):
    if name not in ENV:
        raise ValueError("Unknown credential")
    return "WorkBuddy/acg-hunter/" + name


def vault():
    if os.name != "nt" or not settings().vault:
        raise ValueError("Windows credential manager unavailable")
    from ctypes import wintypes as w

    class Credential(c.Structure):
        _fields_ = [
            ("flags", w.DWORD),
            ("kind", w.DWORD),
            ("target", w.LPWSTR),
            ("comment", w.LPWSTR),
            ("modified", w.FILETIME),
            ("size", w.DWORD),
            ("blob", c.c_void_p),
            ("persist", w.DWORD),
            ("count", w.DWORD),
            ("attributes", c.c_void_p),
            ("alias", w.LPWSTR),
            ("username", w.LPWSTR),
        ]

    return c.WinDLL("advapi32", use_last_error=True), Credential


def saved(name):
    if os.name != "nt" or not settings().vault:
        return None
    api, cred = vault()
    ptr = c.POINTER(cred)()
    if not api.CredReadW(target(name), 1, 0, c.byref(ptr)):
        if c.get_last_error() == 1168:
            return None
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(ptr.contents.blob, ptr.contents.size).decode("utf-16-le")
    finally:
        api.CredFree(ptr)


def read(name):
    return os.getenv(ENV[name]) or saved(name)


def store(name, value, uid):
    api, cred = vault()
    buf = c.create_string_buffer(value.encode("utf-16-le"))
    record = cred(
        kind=1,
        target=target(name),
        size=c.sizeof(buf) - 1,
        persist=2,
        blob=c.cast(buf, c.c_void_p),
        username=str(uid),
    )
    try:
        if not api.CredWriteW(c.byref(record), 0):
            raise c.WinError(c.get_last_error())
    finally:
        c.memset(buf, 0, c.sizeof(buf))


def forget(name):
    api, _ = vault()
    if not api.CredDeleteW(target(name), 1, 0) and c.get_last_error() != 1168:
        raise c.WinError(c.get_last_error())
