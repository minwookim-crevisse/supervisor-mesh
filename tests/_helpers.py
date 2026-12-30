import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def frontmatter(path: Path) -> dict[str, str]:
    m = FRONTMATTER_RE.match(path.read_text(encoding="utf-8"))
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


def invariant_block(text: str) -> str:
    start = text.index("<!-- INVARIANT:BEGIN")
    end = text.index("<!-- INVARIANT:END -->") + len("<!-- INVARIANT:END -->")
    return text[start:end]


def slow(reason: str):
    """Marks a test method or TestCase class for the SLOW tier (WO-0053): it needs a real process or a real timeout,
    so `scripts/test_tier.py fast` leaves it out and `make check` still runs it. `reason` says which real wait."""
    if not reason:
        raise ValueError("slow() needs the reason the test cannot run on an injected clock")

    def mark(obj):
        obj.mesh_slow = reason
        return obj

    return mark
