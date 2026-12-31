"""Review pre-Git WorkBuddy snapshots offline. Only read trusted local source archives."""

import argparse
import ast
import hashlib
import json
import zipfile
from pathlib import Path

from compare_sources import EXTENSIONS, windows


class Normalize(ast.NodeTransformer):
    def visit_Name(self, node):
        node.id = "_"
        return node

    def visit_arg(self, node):
        node.arg = "_"
        return node

    def visit_Constant(self, node):
        node.value = type(node.value).__name__
        return node


def shapes(source):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.name = "_"
            if ast.get_docstring(node) is not None:
                node.body = node.body[1:]
    Normalize().visit(tree)
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and sum(1 for _ in ast.walk(node)) >= 60
        ):
            yield hashlib.sha256(ast.dump(node).encode()).digest()


def read(archive, legacy):
    sources = {}
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            path = Path(item.filename)
            if path.suffix not in EXTENSIONS:
                continue
            if legacy and not {"video-download", "book-download"}.intersection(path.parts):
                continue
            body = z.read(item)
            if body.strip():
                sources[item.filename] = body
    return sources


def signatures(files):
    exact = set(files.values())
    lines = set()
    structures = set()
    skipped = 0
    for data in exact:
        lines.update(windows(data))
    for name, data in files.items():
        if name.endswith((".py", ".worker")):
            try:
                structures.update(shapes(data))
            except SyntaxError:
                skipped += 1
    return exact, lines, structures, skipped


def report(folder, refs):
    legacy = {}
    inventory = {}
    for snapshot in sorted(folder.glob("acg-hunter-*.zip")):
        entries = read(snapshot, True)
        inventory[snapshot.stem] = len(entries)
        legacy.update({snapshot.name + "/" + name: data for name, data in entries.items()})
    if not legacy:
        raise ValueError("No legacy download modules")
    unique, lines, functions, skipped = signatures(legacy)
    results = []
    for path in refs:
        source = read(path, False)
        if not source:
            raise ValueError("Missing upstream code")
        up, segments, methods, ignored = signatures(source)
        results.append(
            dict(
                archive=path.name,
                unique=len(up),
                exact=len(unique & up),
                windows=len(lines & segments),
                functions=len(functions & methods),
                parse_errors=ignored,
            )
        )
    return dict(
        inventory=inventory,
        unique=len(unique),
        functions=len(functions),
        parse_errors=skipped,
        upstream=results,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy", type=Path)
    parser.add_argument("upstream", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.legacy, args.upstream)))
