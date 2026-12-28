"""Portable settings only. No environment, OS credentials, task state or comments."""

import argparse
import hashlib
import json
import os
import tempfile
import tomllib
import uuid
from dataclasses import asdict
from pathlib import Path

from .config import config_path, validate

FORMAT = "acg-hunter.settings.v1"


def render(cfg):
    return (
        f"proxy = {json.dumps(cfg.proxy, ensure_ascii=False)}\n"
        f"vault = {str(cfg.vault).lower()}\nlimit = {cfg.limit}\n"
    ).encode()


def snapshot(cfg):
    return {
        "format": FORMAT,
        "settings": asdict(cfg),
        "sha256": hashlib.sha256(render(cfg)).hexdigest(),
    }


def save(dest, cfg):
    data = json.dumps(snapshot(cfg), indent=2, ensure_ascii=False).encode()
    with dest.open("xb") as f:
        f.write(data)


def read_backup(path):
    with path.open("rb") as f:
        data = f.read(16385)
    if len(data) > 16384:
        raise ValueError("Backup too large")
    doc = json.loads(data.decode("utf8"))
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError("Unsupported backup format")
    cfg = validate(doc.get("settings"))
    if doc != snapshot(cfg):
        raise ValueError("Invalid backup or checksum")
    return cfg


def dispatch(args):
    p = argparse.ArgumentParser(prog="acgh config")
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("backup").add_argument("file", type=Path)
    r = sub.add_parser("restore")
    r.add_argument("file", type=Path)
    r.add_argument("--apply", action="store_true")
    opts = p.parse_args(args)
    path = config_path()
    if path.is_symlink() or path.absolute() == opts.file.absolute():
        raise ValueError("Choose separate regular files")
    exists = path.exists()
    previous = path.read_bytes() if exists else b""
    old = validate(tomllib.loads(previous.decode("utf-8-sig")))
    if opts.action == "backup":
        save(opts.file, old)
        return dict(status="saved", file=str(opts.file), defaults=not exists)
    new = read_backup(opts.file)
    changes = [k for k, v in asdict(old).items() if v != getattr(new, k)]
    result = dict(
        status="preview",
        fields=changes,
        proxy_mode=new.mode(),
        vault=new.vault,
        limit=new.limit,
        target=str(path),
    )
    if not opts.apply or (exists and not changes):
        if opts.apply:
            result["status"] = "unchanged"
        return result
    path.parent.mkdir(parents=True, exist_ok=True)
    if exists:
        rollback = path.with_name(f"{path.name}.{uuid.uuid4().hex}.acgh-backup.json")
        save(rollback, old)
        result["rollback"] = str(rollback)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        pending.write_bytes(render(new))
        if path.is_symlink() or exists != path.exists() or (exists and path.read_bytes() != previous):
            raise ValueError("Config changed during restore")
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)
    return dict(result, status="restored")
