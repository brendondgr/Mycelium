#!/usr/bin/env python3
"""Copy full-text credentials from another project's .env into Mycelium's.

    python3 ops/fulltext/import_keys.py SOURCE_ENV            # show what would change
    python3 ops/fulltext/import_keys.py SOURCE_ENV --apply    # write it

Only the names in KEYS are read. Values are never printed: the report shows
each name and whether it would be added, filled, kept or is missing in the
source. A key already set in the target is kept unless --overwrite is given.
The target (default: .env at the repository root) is rewritten in place with
its other lines, comments and permissions untouched.

Some names differ between projects (PubMedExtraction calls the contact
address PUBMED_EMAIL / UNPAYWALL_EMAIL; Mycelium calls it
FULLTEXT_CONTACT_EMAIL), so each target name lists the source names it
accepts, first match wins. Standard library only; runs on the host.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Mycelium name -> source names to take it from, in order.
KEYS: dict[str, tuple[str, ...]] = {
    "ELSEVIER_API_KEY": ("ELSEVIER_API_KEY",),
    "ELSEVIER_INST_TOKEN": ("ELSEVIER_INST_TOKEN",),
    "SPRINGER_API_KEY": ("SPRINGER_API_KEY",),
    "WILEY_TDM_TOKEN": ("WILEY_TDM_TOKEN",),
    "CORE_API_KEY": ("CORE_API_KEY",),
    "PUBMED_API_KEY": ("PUBMED_API_KEY", "NCBI_API_KEY"),
    "OPEN_ALEX_API_KEY": ("OPEN_ALEX_API_KEY", "OPENALEX_API_KEY"),
    "SEMANTIC_SCHOLAR_API_KEY": ("SEMANTIC_SCHOLAR_API_KEY", "S2_API_KEY"),
    "FULLTEXT_CONTACT_EMAIL": (
        "FULLTEXT_CONTACT_EMAIL",
        "UNPAYWALL_EMAIL",
        "PUBMED_EMAIL",
        "CONTACT_EMAIL",
    ),
}

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


def _value(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    # An unquoted value ends at an inline comment.
    return re.split(r"\s+#", raw, maxsplit=1)[0].strip()


def read_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = _LINE.match(line)
        if m:
            out[m.group(1)] = _value(m.group(2))
    return out


def _quote(value: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_@.:/+=,-]*", value):
        return value
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def plan(source: dict[str, str], target: dict[str, str], overwrite: bool):
    """[(name, action, value or None)]; action is add/fill/replace/keep/missing."""
    rows = []
    for name, aliases in KEYS.items():
        value = next((source[a] for a in aliases if source.get(a)), "")
        current = target.get(name)
        if not value:
            rows.append((name, "missing", None))
        elif current is None:
            rows.append((name, "add", value))
        elif not current:
            rows.append((name, "fill", value))
        elif overwrite and current != value:
            rows.append((name, "replace", value))
        else:
            rows.append((name, "keep", None))
    return rows


def write(target_path: Path, rows) -> None:
    changes = {n: v for n, a, v in rows if a in ("add", "fill", "replace")}
    if not changes:
        return
    lines = target_path.read_text(encoding="utf-8").splitlines()
    done = set()
    for i, line in enumerate(lines):
        m = _LINE.match(line)
        if m and m.group(1) in changes and m.group(1) not in done:
            lines[i] = f"{m.group(1)}={_quote(changes[m.group(1)])}"
            done.add(m.group(1))
    added = [n for n in changes if n not in done]
    if added:
        lines += ["", "# Full-text sources (imported by ops/fulltext/import_keys.py)"]
        lines += [f"{n}={_quote(changes[n])}" for n in added]
    mode = target_path.stat().st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=target_path.parent, prefix=".env.import.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        os.chmod(tmp, mode)
        os.replace(tmp, target_path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("source", type=Path, help="the .env to copy keys from")
    p.add_argument("--target", type=Path, default=REPO_ROOT / ".env")
    p.add_argument("--apply", action="store_true", help="write the changes")
    p.add_argument(
        "--overwrite", action="store_true", help="replace keys already set"
    )
    args = p.parse_args(argv)
    for path in (args.source, args.target):
        if not path.is_file():
            print(f"no such file: {path}", file=sys.stderr)
            return 2
    rows = plan(read_env(args.source), read_env(args.target), args.overwrite)
    width = max(len(n) for n in KEYS)
    for name, action, _ in rows:
        print(f"  {name:<{width}}  {action}")
    changing = sum(a in ("add", "fill", "replace") for _, a, _ in rows)
    if not args.apply:
        print(f"\n{changing} to write. Re-run with --apply to write {args.target}.")
        return 0
    write(args.target, rows)
    print(f"\nWrote {changing} key(s) to {args.target} (values not shown).")
    if changing:
        print("Restart the backend and worker to load them: make restart")
    return 0


if __name__ == "__main__":
    sys.exit(main())
