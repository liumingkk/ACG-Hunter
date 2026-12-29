"""Shared version and archive conventions for release tooling."""

import os
import re
import time
import zipfile


def version_at(root):
    source = (root / "src/acg_hunter/__init__.py").read_text("utf8")
    return re.search(r'^__version__ = "(\d+\.\d+\.\d+(?:rc\d+(?:\.post\d+)?)?)"$', source, re.M)[1]


def semver(version):
    return re.sub(
        r"rc(\d+)(?:\.post(\d+))?$", lambda m: "-rc." + ".".join(filter(None, m.groups())), version
    )


def write_entry(archive, name, data):
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "315532800"))
    entry = zipfile.ZipInfo(name, time.gmtime(max(315532800, epoch))[:6])
    entry.create_system = 3
    entry.external_attr = 0o100644 << 16
    archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
