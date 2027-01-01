"""The rule ledger as data (WO-0098 F4; docs/designs/mesh-on-orca.md section 11). One row = one project `Rule`.

Format: CSV (RFC 4180, UTF-8, header row = `COLUMNS` in that order). Why CSV: a person reads it as a table in any
spreadsheet, in a code host's file view and with `column -s, -t`; a statement may hold commas, pipes or quotes and
the csv module quotes them losslessly (a markdown table would need hand-rolled pipe escaping to parse back); stdlib
`csv` reads and writes it. A list cell (`enforced_at`) separates its values with `;`.

    validate_text(text, previous=None)   -> Report: errors, rows, procedure, no_case, removed, summary()
    convert(markdown, columns, values=None, defaults=None)
                                         -> Converted: rows, rejected (line + defects), unmapped source columns
    to_csv(rows)                         -> the ledger text

Columns: `status` is the decision (proposed, accepted, removed); `enforcement_state`, right after it, is whether the
rule is actually held (planned; claimed = recorded as built, not seen; confirmed = seen in code or in a check). Both
are required. `case` is optional: empty, `judgment_only` or free text.

Rules of the validator: the header is exactly the columns; `REQUIRED` cells are non-empty (a row with no
`grounded_in` or no `enforced_at` fails); values are in `ALLOWED`; ids match `BR-<area>-<n>` and are unique; with the
previous ledger, every previous id is still there and a removed id stays removed (ids are never reused).
`procedure` (nothing checks it) passes and is counted in the summary line; so is a row with no case, which never fails.

The converter maps source headers to ledger columns with the caller's column map and, optionally, source values to
allowed values with the caller's value map (column -> {source value: ledger value}; in a list column each member is
mapped, and a member mapped to a value already in the cell is not repeated). The caller's defaults map (column ->
constant) fills a cell that is still empty after mapping, for a column the source does not carry. mesh ships no map.
It never guesses: a value with no mapping is taken verbatim and validated; a row that does not fit is listed with its
defects, never dropped. Every row of every table in the markdown counts. An empty cell, `-` or a dash is empty.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

COLUMNS = (
    "id",
    "statement",
    "kind",
    "enforced_at",
    "on_violation",
    "grounded_in",
    "case",
    "status",
    "enforcement_state",
    "class",
    "review_trigger",
)
REQUIRED = ("id", "statement", "kind", "enforced_at", "grounded_in", "status", "enforcement_state")
ALLOWED = {
    "kind": ("definition", "constraint", "guardrail", "display"),
    "enforced_at": ("function", "action_check", "store", "query", "test", "gate", "hook", "forge_rule", "procedure"),
    "on_violation": ("refuse", "exception", "show"),
    "status": ("proposed", "accepted", "removed"),
    "enforcement_state": ("planned", "claimed", "confirmed"),
    "class": ("A", "B", "C"),
}
LIST_COLUMNS = ("enforced_at",)
ID_RE = re.compile(r"BR-[A-Z0-9]+-[0-9]+")
EMPTY = ("", "-", "\u2014", "\u2013")  # empty, hyphen, em dash, en dash


def _values(column: str, cell: str) -> list[str]:
    return [v.strip() for v in cell.split(";")] if column in LIST_COLUMNS else [cell]


def row_defects(row: dict[str, str]) -> list[str]:
    """Defect kinds of one ledger row (`missing:<col>`, `not_allowed:<col>`, `bad_id`); [] when it fits."""
    defects = []
    for column in REQUIRED:
        if not row.get(column, "").strip():
            defects.append(f"missing:{column}")
    for column, allowed in ALLOWED.items():
        cell = row.get(column, "").strip()
        if not cell:
            continue
        values = _values(column, cell)
        if any(v not in allowed for v in values) or len(set(values)) != len(values):
            defects.append(f"not_allowed:{column}")
    rid = row.get("id", "").strip()
    if rid and not ID_RE.fullmatch(rid):
        defects.append("bad_id")
    return defects


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    rows: int = 0
    procedure: int = 0
    no_case: int = 0
    removed: int = 0

    def summary(self) -> str:
        return (
            f"ledger: {self.rows} rows, {self.procedure} procedure, {self.no_case} no case, {self.removed} removed, "
            f"{len(self.errors)} errors"
        )


def _read(text: str, report: Report) -> list[tuple[int, dict[str, str]]] | None:
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if header is None:
        report.errors.append("empty ledger: no header row")
        return None
    header = [h.strip() for h in header]
    missing = [c for c in COLUMNS if c not in header]
    unknown = [h for h in header if h not in COLUMNS]
    if missing or unknown or len(header) != len(COLUMNS):
        report.errors.append(f"header: missing {missing}, unknown {unknown}; it must be exactly {list(COLUMNS)}")
        return None
    rows = []
    for cells in reader:
        line = reader.line_num
        if not cells:
            continue
        if len(cells) != len(header):
            report.errors.append(f"line {line}: {len(cells)} cells, the header has {len(header)}")
            continue
        rows.append((line, dict(zip(header, cells))))
    return rows


def validate_text(text: str, previous: str | None = None) -> Report:
    report = Report()
    rows = _read(text, report)
    if rows is None:
        return report
    seen: dict[str, str] = {}
    for line, row in rows:
        report.rows += 1
        for defect in row_defects(row):
            report.errors.append(f"line {line}: {defect}")
        rid = row["id"].strip()
        if rid in seen:
            report.errors.append(f"line {line}: duplicate id {rid}")
        seen.setdefault(rid, row["status"].strip())
        if "procedure" in _values("enforced_at", row["enforced_at"].strip()):
            report.procedure += 1
        if not row["case"].strip():
            report.no_case += 1
        if row["status"].strip() == "removed":
            report.removed += 1
    if previous is not None:
        before = Report()
        old = _read(previous, before) or []
        for _, row in old:
            rid = row["id"].strip()
            if rid not in seen:
                report.errors.append(
                    f"id {rid} is in the previous ledger and gone: a rule is marked removed, not deleted"
                )
            elif row["status"].strip() == "removed" and seen[rid] != "removed":
                report.errors.append(f"id {rid} was removed and is back: an id is never reused")
        report.errors.extend(f"previous ledger: {e}" for e in before.errors if e.startswith("header"))
    return report


# ---------------------------------------------------------------- markdown -> ledger
_SEPARATOR = re.compile(r"\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?")


def _cells(line: str) -> list[str]:
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") and not body.endswith("\\|") else body
    cells = re.split(r"(?<!\\)\|", body)
    return [c.strip().replace("\\|", "|") for c in cells]


def _tables(markdown: str):
    """(header cells, [(line number, cells)]) for every table: a `|` line followed by a separator line."""
    lines = markdown.split("\n")
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|") and i + 1 < len(lines) and _SEPARATOR.fullmatch(lines[i + 1].strip()):
            header = _cells(lines[i])
            body = []
            j = i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                body.append((j + 1, _cells(lines[j])))
                j += 1
            yield header, body
            i = j
        else:
            i += 1


@dataclass
class Converted:
    rows: list[dict[str, str]]
    rejected: list[dict]  # {"line": n, "defects": [...]}
    unmapped: list[str]  # source headers the column map does not name
    total: int

    def defect_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in self.rejected:
            for d in r["defects"]:
                counts[d] = counts.get(d, 0) + 1
        return dict(sorted(counts.items()))


def _check_maps(columns: object, values: object, defaults: object) -> None:
    if not isinstance(columns, dict) or not columns:
        raise ValueError("the column map is a non-empty object: source header -> ledger column")
    targets = list(columns.values())
    if any(not isinstance(k, str) for k in columns) or any(t not in COLUMNS for t in targets):
        raise ValueError(f"the column map names ledger columns only: {list(COLUMNS)}")
    if len(set(targets)) != len(targets):
        raise ValueError("the column map names a ledger column twice")
    if defaults is not None and (
        not isinstance(defaults, dict)
        or any(c not in COLUMNS or c == "id" or not isinstance(v, str) for c, v in defaults.items())
    ):
        raise ValueError("the defaults map is an object: ledger column (not id) -> constant string")
    if values is None:
        return
    if not isinstance(values, dict) or any(c not in COLUMNS or not isinstance(m, dict) for c, m in values.items()):
        raise ValueError("the value map is an object: ledger column -> {source value: ledger value}")
    if any(not isinstance(k, str) or not isinstance(v, str) for m in values.values() for k, v in m.items()):
        raise ValueError("the value map maps strings to strings")


def _map_cell(column: str, cell: str, values: dict) -> str:
    cell = "" if cell.strip() in EMPTY else cell.strip()
    table = values.get(column, {})
    if column in LIST_COLUMNS and cell:
        mapped = [table.get(p.strip(), p.strip()) for p in re.split(r"[,;]", cell) if p.strip()]
        return ";".join(dict.fromkeys(mapped))  # every member, each value once, in source order
    return table.get(cell, cell)


def convert(markdown: str, columns: dict, values: dict | None = None, defaults: dict | None = None) -> Converted:
    """ValueError for an unusable column, value or defaults map; otherwise every table row converts or is rejected."""
    _check_maps(columns, values, defaults)
    values = values or {}
    defaults = defaults or {}
    rows: list[dict[str, str]] = []
    rejected: list[dict] = []
    unmapped: list[str] = []
    parsed = []
    for header, body in _tables(markdown):
        unmapped.extend(h for h in header if h not in columns and h not in unmapped)
        parsed.extend((line, header, cells) for line, cells in body)
    seen: set[str] = set()
    for line, header, cells in parsed:
        if len(cells) != len(header):
            rejected.append({"line": line, "defects": ["cell_count"]})
            continue
        row = dict.fromkeys(COLUMNS, "")
        for h, cell in zip(header, cells):
            if h in columns:
                row[columns[h]] = _map_cell(columns[h], cell, values)
        for column, constant in defaults.items():
            row[column] = row[column] or constant
        defects = row_defects(row)
        rid = row["id"]
        if rid and rid in seen:
            defects.append("duplicate_id")
        if rid:
            seen.add(rid)
        if defects:
            rejected.append({"line": line, "defects": sorted(defects)})
        else:
            rows.append(row)
    return Converted(rows, rejected, unmapped, len(parsed))


def to_csv(rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(COLUMNS), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
