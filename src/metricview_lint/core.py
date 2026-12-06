"""Diagnostics, the rule registry and the lint entry points."""

from __future__ import annotations

import enum
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path as FsPath

from .loader import (
    Document,
    LoadError,
    Path,
    extract_from_dbt_model,
    extract_from_sql,
    is_dbt_metric_view,
    load_yaml,
)


class Severity(str, enum.Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Diagnostic:
    code: str
    severity: Severity
    message: str
    line: int | None = None
    path: Path = ()
    file: str | None = None

    @property
    def location(self) -> str:
        return ".".join(str(p) if isinstance(p, str) else f"[{p}]" for p in self.path).replace(
            ".[", "["
        )

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity.value,
            "message": self.message,
            "file": self.file,
            "line": self.line,
            "path": self.location,
        }


@dataclass(frozen=True)
class Rule:
    code: str
    severity: Severity
    summary: str
    check: Callable[[Document], Iterator[tuple[str, Path]]]


RULES: dict[str, Rule] = {}


def rule(code: str, severity: Severity, summary: str):
    """Register a check. The check yields `(message, path)` pairs."""

    def decorator(fn: Callable[[Document], Iterator[tuple[str, Path]]]):
        if code in RULES:
            raise ValueError(f"duplicate rule code {code}")
        RULES[code] = Rule(code, severity, summary, fn)
        return fn

    return decorator


# Codes produced outside the rule registry.
PARSE_ERROR = "MV000"
DUPLICATE_KEY = "MV001"


def lint_document(doc: Document, disabled: frozenset[str] = frozenset()) -> list[Diagnostic]:
    from . import rules  # noqa: F401  (registers rules on import)

    out: list[Diagnostic] = []
    for r in RULES.values():
        if r.code in disabled:
            continue
        for message, path in r.check(doc):
            out.append(Diagnostic(r.code, r.severity, message, doc.line_of(path), path))
    return out


_DIRECTIVE = re.compile(
    r"#\s*metricview-lint:\s*(disable-file|disable-next-line|disable)\b(?:\s*=\s*([A-Za-z0-9_,\s]+))?"
)
ALL = "*"


@dataclass
class Suppressions:
    """Inline `# metricview-lint: disable...` comments found in a YAML body.

    - `# metricview-lint: disable=MV106` at the end of a line silences that line.
      On a line of its own it silences the next line.
    - `# metricview-lint: disable-next-line=MV106` silences the next line.
    - `# metricview-lint: disable-file=MV201,MV106` silences the whole body.
    Leaving out `=CODES` silences every rule.
    """

    file: frozenset[str] = frozenset()
    by_line: dict[int, frozenset[str]] = field(default_factory=dict)

    @classmethod
    def parse(cls, text: str, line_offset: int = 0) -> Suppressions:
        file: set[str] = set()
        by_line: dict[int, set[str]] = {}
        for i, raw in enumerate(text.splitlines(), start=1):
            m = _DIRECTIVE.search(raw)
            if not m:
                continue
            kind, codes_raw = m.group(1), m.group(2)
            codes = (
                {c.strip().upper() for c in codes_raw.split(",") if c.strip()}
                if codes_raw
                else {ALL}
            )
            if kind == "disable-file":
                file |= codes
                continue
            own_line = raw[: m.start()].strip() == ""
            target = i + 1 if kind == "disable-next-line" or own_line else i
            by_line.setdefault(target + line_offset, set()).update(codes)
        return cls(frozenset(file), {k: frozenset(v) for k, v in by_line.items()})

    def silences(self, d: Diagnostic) -> bool:
        codes = self.file | self.by_line.get(d.line or -1, frozenset())
        return ALL in codes or d.code in codes


def lint_text(
    text: str, *, line_offset: int = 0, disabled: frozenset[str] = frozenset()
) -> list[Diagnostic]:
    """Lint a single metric view YAML body."""
    suppressions = Suppressions.parse(text, line_offset)
    return [d for d in _lint_text(text, line_offset, disabled) if not suppressions.silences(d)]


def _lint_text(text: str, line_offset: int, disabled: frozenset[str]) -> list[Diagnostic]:
    try:
        doc, dupes = load_yaml(text, line_offset)
    except LoadError as exc:
        return [Diagnostic(PARSE_ERROR, Severity.ERROR, exc.message, exc.line)]
    diags = []
    if DUPLICATE_KEY not in disabled:
        diags = [
            Diagnostic(
                DUPLICATE_KEY,
                Severity.ERROR,
                f"duplicate key '{path[-1]}' (the later value silently wins)",
                line,
                path,
            )
            for path, line in dupes
        ]
    return sorted(diags + lint_document(doc, disabled), key=lambda d: (d.line or 0, d.code))


_MARKERS = ("source", "fields", "dimensions", "measures")


def looks_like_metric_view(text: str) -> bool:
    """True when a YAML document has a top-level key only metric views use.

    Lets the CLI and pre-commit hook run over a whole repo without flagging
    unrelated YAML (CI configs, docker-compose files, ...).
    """
    try:
        doc, _ = load_yaml(text)
    except LoadError:
        return True  # report the parse error rather than hiding the file
    return isinstance(doc.data, dict) and any(k in doc.data for k in _MARKERS)


def lint_file(
    path: str | FsPath,
    disabled: frozenset[str] = frozenset(),
    *,
    skip_non_metric_views: bool = False,
) -> list[Diagnostic]:
    """Lint a `.yaml`/`.yml` metric view, every metric view inside a `.sql` file,
    or a dbt-databricks model with `materialized='metric_view'`."""
    p = FsPath(path)
    text = p.read_text(encoding="utf-8")
    if skip_non_metric_views and p.suffix.lower() != ".sql" and not looks_like_metric_view(text):
        return []
    if p.suffix.lower() == ".sql":
        diags: list[Diagnostic] = []
        snippets = (
            [extract_from_dbt_model(text)] if is_dbt_metric_view(text) else extract_from_sql(text)
        )
        for snippet in snippets:
            diags += lint_text(snippet.text, line_offset=snippet.line_offset, disabled=disabled)
    else:
        diags = lint_text(text, disabled=disabled)
    return [Diagnostic(d.code, d.severity, d.message, d.line, d.path, str(path)) for d in diags]
