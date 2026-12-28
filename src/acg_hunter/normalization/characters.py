"""Match by entity ID, never substitute character names globally."""

import json
import re
from pathlib import Path
from unicodedata import normalize


def norm(s):
    return re.sub(r"\s+", "", normalize("NFKC", s)).casefold()


EXTRA = json.loads(Path(__file__).with_name("aliases.json").read_text("utf8"))


def labels(row):
    return list(
        dict.fromkeys(
            n
            for n in [
                row.get("name_cn"),
                row.get("name"),
                *row.get("aliases", []),
                *EXTRA.get(str(row["id"]), []),
            ]
            if n and isinstance(n, str)
        )
    )


def resolve(term):
    return [
        {"id": int(key), "names": values}
        for key, values in EXTRA.items()
        if any(norm(term) == norm(v) for v in values)
    ]
