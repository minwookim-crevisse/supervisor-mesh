#!/usr/bin/env python3
"""supervisor-mesh CLI: the second front door over the SAME tool functions as the MCP server.

    mesh <tool> [--<arg> VALUE ...] [--json '{...}']   one subcommand per entry of `tools.REGISTRY` (derived, never
                                                       listed by hand); prints the tool's JSON result on stdout;
                                                       exit 0 ok, 1 refused or failed, 2 usage error
    mesh event record --source terminal                the section-9a UserPromptSubmit hook (via .mesh/bin/mesh)
    mesh liveness [--json]                             D143: one read-only liveness pass over the project's leads
    mesh liveness --once                               D143: one pass that writes events lines and sends due alerts
    mesh liveness install|uninstall [--yes] [--dry-run] D143 W8, operator only: the per-user systemd timer
    mesh graph export --mesh-dir DIR --out DIR         WO-0098: a project's graph from its records (read-only input)
    mesh graph validate DIR                            WO-0098: check DIR/knowledge/ (DIR = export's --out)
    mesh ledger validate FILE [--previous FILE]        WO-0098: the rule ledger (CSV), summary line first
    mesh ledger convert --from MD --to CSV --columns MAP [--values MAP] [--defaults MAP]
                                                       WO-0098: a markdown table ledger to the CSV ledger. A MAP is
                                                       JSON text when it starts with `{`, else a file path (WO-0101)
    mesh ruling record --question Q --decision D --by pm|operator --category C --reversible yes|no
         [--option O ...] [--recommendation TEXT --recommended-by NAME --outcome O [--recommendation-short S]]
         [--order ID] [--base-commit SHA] [--locator TEXT]
                                                       WO-0101: append one ruling to .mesh/rulings.jsonl (the base
                                                       commit defaults to the project's git HEAD); prints the record

Options are derived from each tool's args dataclass: a boolean is a flag, a string (or enum) is taken as typed, and
anything structured (lists, objects) is JSON. `--json` supplies the whole argument object; explicit options win.

`event record` reads the hook's JSON from stdin and records the prompt as an operator event ONLY when the payload is a
UserPromptSubmit event with a session id, the prompt is not a projmux coordination envelope (a peer message), the
caller is a role=pm pane of this project (D82) whose claude process is an ancestor of this process (D96, hook_error
`parent_not_pm_claude`), exactly one live role=pm agent exists (D109, `pm_ambiguous`), the agent is the pinned PM
(`pm_not_pinned`, `not_pinned_pm`), the hook's session id and transcript path are that agent's live ones as projmux
reports them on THIS event (D118, `session_not_pm`; projmux unavailable is `projmux_unavailable`: fail closed). It is
recorded as a CANDIDATE (D123: Claude writes the prompt's transcript entry only after the hook returns): the D110
transcript proof runs when a tool first cites it (`layers.resolve_event`). A `re-pin <own agent uid>` prompt from a
role=pm pane is recorded as a pending re-pin instead (D114: mesh_init apply decides; `re_pin_not_self` when it names
another uid). The pin rules are `mesh/pin.py`'s (`pin.hook_decision`, `pin.record_repin`). Anything else records
nothing. It prints nothing (a UserPromptSubmit hook's stdout would join the prompt) and exits 0 on every error,
leaving a `hook_error` line (a fixed code, never a value) in .mesh/events.jsonl.

The project root is `CLAUDE_PROJECT_DIR` when set, else the working directory.
"""

import sys

if sys.version_info < (3, 11):  # before any mesh import (StrEnum, tomllib)
    sys.stderr.write("supervisor-mesh: python3 >= 3.11 is required\n")
    sys.exit(3)

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import types  # noqa: E402
import typing  # noqa: E402
from dataclasses import MISSING, fields  # noqa: E402
from enum import Enum  # noqa: E402
from pathlib import Path  # noqa: E402

if __name__ == "__main__":
    sys.path[0] = str(Path(__file__).resolve().parents[1])  # the plugin root, not mesh/

from mesh import git, graph, host, layers, ledger, rulings, tools  # noqa: E402
from mesh.model import Busy, MeshError, NotInitialized  # noqa: E402

try:  # `import a.b`, not `from a import b`: with the file absent only this form raises ModuleNotFoundError
    import mesh.host_projmux as host_projmux  # noqa: E402
except ModuleNotFoundError as exc:  # design D-4: ONLY the adapter itself being absent selects the null host
    if exc.name != "mesh.host_projmux":
        raise  # the adapter is present but broken (a pane module missing): fail at start, never a silent null host
    host_projmux = None


def _root(env) -> Path:
    return Path(env.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()


def _host(env) -> tools.Host:
    """The host of this process (design 2.5): the projmux adapter, or the null host, said once on stderr."""
    if host_projmux is None:
        layers.log(host.NULL_HOST_NOTICE)
        return tools.NULL_HOST
    return host_projmux.ProjmuxHost(env)


def _plain(tp) -> str:
    """'bool', 'str' (taken as typed) or 'json' for a field type."""
    args = [a for a in typing.get_args(tp) if a is not type(None)]
    if typing.get_origin(tp) in (typing.Union, types.UnionType) and len(args) == 1:
        tp = args[0]
    if tp is bool:
        return "bool"
    if tp is str or typing.get_origin(tp) is typing.Literal or (isinstance(tp, type) and issubclass(tp, Enum)):
        return "str"
    return "json"


def _json_arg(text: str):
    try:
        return layers.parse_json(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not JSON: {text[:40]!r}") from None


def _map_arg(text: str):
    """A map option of `mesh ledger convert` (WO-0101 Must 5): JSON text when its first non-blank character is `{`
    (every map is an object), otherwise the path of a file holding that JSON. A path is never parsed as JSON text and
    JSON text is never opened as a path; a file named with a leading `{` is given as `./{...`."""
    if text.lstrip().startswith("{"):
        return _json_arg(text)
    try:
        content = Path(text).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise argparse.ArgumentTypeError(f"not JSON text (no leading '{{') and not a readable file: {text[:80]!r} "
                                         f"({type(exc).__name__})") from None
    try:
        return layers.parse_json(content)
    except ValueError:
        raise argparse.ArgumentTypeError(f"the file {text[:80]!r} does not hold JSON") from None


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="mesh", description="supervisor-mesh CLI (the MCP tools, plus the event hook)")
    sub = ap.add_subparsers(dest="_tool", required=True, metavar="<command>")  # F5: not a field name (`command`)
    for t in tools.REGISTRY.values():
        sp = sub.add_parser(t.name, help=t.description.split(". ")[0], description=t.description)
        sp.add_argument("--json", type=_json_arg, default=None, help="the whole argument object as JSON")
        hints = typing.get_type_hints(t.args)
        for f in fields(t.args):
            kind = _plain(hints[f.name])
            flag = "--" + f.name.replace("_", "-")
            required = f.default is MISSING and f.default_factory is MISSING
            note = f.metadata.get("doc", "") + (" (required)" if required else "")
            if kind == "bool":
                sp.add_argument(flag, dest=f.name, action="store_true", default=None, help=note)
            else:
                sp.add_argument(
                    flag,
                    dest=f.name,
                    type=_json_arg if kind == "json" else str,
                    default=None,
                    help=(note + " (JSON)" if kind == "json" else note),
                )
    ev = sub.add_parser("event", help="operator events (the section-9a hook)")
    ev_sub = ev.add_subparsers(dest="event_command", required=True, metavar="<event command>")
    rec = ev_sub.add_parser("record", help="record the hook's prompt as an operator event (PM pane only)")
    rec.add_argument("--source", choices=["terminal"], default="terminal")
    lv = sub.add_parser("liveness", help="D143: is each lead doing anything (read-only)")
    lv.add_argument("--json", dest="as_json", action="store_true", help="print the rows as JSON")
    lv.add_argument("--once", action="store_true", help="one pass that writes events lines and sends due alerts")
    lv.add_argument("action", nargs="?", choices=["install", "uninstall"], help="operator only: the systemd timer")
    lv.add_argument("--yes", action="store_true", help="install / uninstall for real (else print only)")
    lv.add_argument("--dry-run", dest="dry_run", action="store_true", help="print only")
    gr = sub.add_parser("graph", help="WO-0098: a project's graph from its own records")
    gr_sub = gr.add_subparsers(dest="graph_command", required=True, metavar="<graph command>")
    gx = gr_sub.add_parser("export", help="write knowledge/nodes.jsonl and edges.jsonl (the input is only read)")
    gx.add_argument("--mesh-dir", dest="mesh_dir", required=True, help="the .mesh directory (or a copy of it)")
    gx.add_argument("--out", required=True, help="the directory knowledge/ is written under")
    gv = gr_sub.add_parser("validate", help="schema per class, dangling edges, duplicate ids")
    gv.add_argument("out_dir", help="the directory given to export as --out: knowledge/ under it is checked")
    lg = sub.add_parser("ledger", help="WO-0098: the rule ledger (section 11 columns, CSV)")
    lg_sub = lg.add_subparsers(dest="ledger_command", required=True, metavar="<ledger command>")
    lv_ = lg_sub.add_parser("validate", help="columns, allowed values, unique ids; prints the summary line")
    lv_.add_argument("ledger_file", help="the CSV ledger")
    lv_.add_argument("--previous", help="the ledger before this change: ids are never deleted or reused")
    lc = lg_sub.add_parser("convert", help="a markdown table ledger to the CSV ledger; lists the rows that do not fit")
    lc.add_argument("--from", dest="source", required=True, help="the markdown file (every table row counts)")
    lc.add_argument("--to", dest="target", required=True, help="the CSV ledger to write (never overwritten)")
    maps = " (JSON text starting with '{', or a file path)"
    lc.add_argument("--columns", type=_map_arg, required=True, help="source header -> ledger column" + maps)
    lc.add_argument("--values", type=_map_arg, default=None, help="ledger column -> {source value: value}" + maps)
    lc.add_argument("--defaults", type=_map_arg, default=None, help="ledger column -> constant for empty cells" + maps)
    ru = sub.add_parser("ruling", help="WO-0101: rulings recorded when they are made (.mesh/rulings.jsonl)")
    ru_sub = ru.add_subparsers(dest="ruling_command", required=True, metavar="<ruling command>")
    rr = ru_sub.add_parser("record", help="append one ruling (append-only, under the state lock)")
    rr.add_argument("--question", required=True, help="the question in neutral words, with the facts the asker had")
    rr.add_argument("--option", dest="options", action="append", default=None, help="one option; repeat, in order")
    rr.add_argument("--recommendation", help="the recommendation in full, as written (at most 1200 characters)")
    rr.add_argument("--recommendation-short", dest="recommendation_short", help="a short form (default: the full text)")
    rr.add_argument("--recommended-by", dest="recommended_by", help="who made the recommendation (a name as given)")
    rr.add_argument("--outcome", choices=rulings.OUTCOMES[:3], help="the ruling against the recommendation")
    rr.add_argument("--decision", required=True, help="the ruling")
    rr.add_argument("--by", required=True, choices=rulings.DECIDERS, help="who decided (as given, not checked)")
    rr.add_argument("--category", required=True, choices=rulings.CATEGORIES)
    rr.add_argument("--reversible", required=True, choices=["yes", "no"])
    rr.add_argument("--order", help="the work item (WO-NNNN), or DEC-NNNN / D<n>, if any")
    rr.add_argument("--base-commit", dest="base_commit", help="the commit the question stands on (default: HEAD)")
    rr.add_argument("--locator", help="where the question came up (a report or order section), added to source")
    return ap


def ruling_command(ns: argparse.Namespace, env) -> int:
    """`mesh ruling record`: exit 0 appended (the record on stdout), 1 refused (the problems on stdout), 2 not a mesh
    project or the lock is busy."""
    root = _root(env)
    base = ns.base_commit or git.head(root, env)
    try:
        record = rulings.append(
            root / ".mesh",
            question=ns.question,
            decision=ns.decision,
            by=ns.by,
            category=ns.category,
            reversible=ns.reversible == "yes",
            base_commit=base,
            order=ns.order,
            options=ns.options,
            recommendation=ns.recommendation,
            recommended_by=ns.recommended_by,
            recommendation_short=ns.recommendation_short,
            outcome=ns.outcome,
            locator=ns.locator,
        )
    except rulings.RulingRefused as refused:
        sys.stdout.write(json.dumps({"ok": False, "problems": refused.problems}, ensure_ascii=False) + "\n")
        return 1
    except (NotInitialized, Busy) as exc:
        layers.log(f"ruling record: {exc}")
        return 2
    sys.stdout.write(json.dumps({"ok": True, "record": record}, ensure_ascii=False, sort_keys=True) + "\n")
    return 0


def ledger_command(ns: argparse.Namespace) -> int:
    """`mesh ledger validate|convert`: exit 0 ok, 1 errors or rejected rows, 2 unusable input."""
    if ns.ledger_command == "validate":
        try:
            text = Path(ns.ledger_file).read_text(encoding="utf-8")
            previous = Path(ns.previous).read_text(encoding="utf-8") if ns.previous else None
        except (OSError, UnicodeDecodeError) as exc:
            layers.log(f"ledger validate: {type(exc).__name__}")
            return 2
        report = ledger.validate_text(text, previous)
        sys.stdout.write("".join(line + "\n" for line in [report.summary(), *report.errors]))
        return 1 if report.errors else 0
    target = Path(ns.target)
    if target.exists():
        layers.log("ledger convert: the target exists; a ledger is never overwritten")
        return 2
    try:
        result = ledger.convert(Path(ns.source).read_text(encoding="utf-8"), ns.columns, ns.values, ns.defaults)
    except ValueError as exc:  # the converter's own fixed texts
        layers.log(f"ledger convert: {exc}")
        return 2
    except OSError as exc:
        layers.log(f"ledger convert: {type(exc).__name__}")
        return 2
    target.write_text(ledger.to_csv(result.rows), encoding="utf-8")
    report = {
        "total": result.total,
        "converted": len(result.rows),
        "rejected": len(result.rejected),
        "defects": result.defect_counts(),
        "rejected_rows": result.rejected,
        "unmapped_columns": result.unmapped,
    }
    sys.stdout.write(json.dumps(report, ensure_ascii=False, sort_keys=True) + "\n")
    return 1 if result.rejected else 0


def graph_command(ns: argparse.Namespace) -> int:
    """`mesh graph export|validate`: exit 0 ok, 1 invalid graph, 2 unusable input. Prints JSON on stdout."""
    if ns.graph_command == "validate":
        errors = graph.validate(Path(ns.out_dir) / "knowledge")
        sys.stdout.write(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False) + "\n")
        return 1 if errors else 0
    try:
        summary = graph.export(Path(ns.mesh_dir), Path(ns.out))
    except ValueError as exc:  # the exporter's own fixed texts
        layers.log(f"graph export: {exc}")
        return 2
    except (MeshError, OSError) as exc:
        layers.log(f"graph export: {type(exc).__name__}")
        return 2
    sys.stdout.write(json.dumps(summary, ensure_ascii=False, sort_keys=True) + "\n")
    return 0


def _no_adapter(code: int) -> int:
    """PM ruling D-1: a pane-only command without the adapter says so once on stderr and does nothing."""
    layers.log(host.NULL_HOST_NOTICE)
    return code


def liveness_units(env, action: str, yes: bool, dry_run: bool) -> int:
    """D143 W8 (the body is the adapter's: `host_projmux.liveness_units`). Without the adapter: one line, exit 2."""
    if host_projmux is None:
        return _no_adapter(2)
    return host_projmux.liveness_units(_root(env), env, action, yes, dry_run)


def liveness_once(env) -> int:
    """D143 W5 (the body is the adapter's: `host_projmux.liveness_once`). Without the adapter: one line, exit 2."""
    if host_projmux is None:
        return _no_adapter(2)
    return host_projmux.liveness_once(_root(env), env)


def liveness_report(env, as_json: bool) -> int:
    """D143 W3 (the body is the adapter's: `host_projmux.liveness_report`). Without the adapter: one line, exit 2."""
    if host_projmux is None:
        return _no_adapter(2)
    return host_projmux.liveness_report(_root(env), env, as_json)


def call_tool(name: str, ns: argparse.Namespace, env) -> int:
    args = dict(ns.json or {}) if isinstance(ns.json, dict) or ns.json is None else None
    if args is None:
        layers.log("--json must be an object")
        return 2
    for f in fields(tools.REGISTRY[name].args):
        value = getattr(ns, f.name, None)
        if value is not None:
            args[f.name] = value
    ctx = tools.Context.for_project(_root(env), env, host=_host(env))
    result = tools.call(ctx, name, args)
    sys.stdout.write(json.dumps(result.data, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0 if result.ok else 1


COORDINATION_KIND = layers.COORDINATION_KIND  # moved to layers (WO-0107): pure payload parsing, re-exported here
is_coordination_envelope = layers.is_coordination_envelope
operator_prompt = layers.operator_prompt


def record_event(env, stdin) -> int:
    """The section-9a hook (see the module docstring); the body is the adapter's (`host_projmux.record_event`).
    Without the adapter it records nothing and exits 0 (the hook never blocks the prompt), after the one line."""
    if host_projmux is None:
        return _no_adapter(0)
    return host_projmux.record_event(_root(env), env, stdin)


def main(argv=None, env=None) -> int:
    env = dict(os.environ if env is None else env)
    ns = parser().parse_args(argv)
    if ns._tool == "event":
        layers.quiet_stdout()  # a UserPromptSubmit hook's stdout would be added to the prompt
        return record_event(env, sys.stdin)
    if ns._tool == "liveness":
        if ns.action:
            return liveness_units(env, ns.action, ns.yes, ns.dry_run)
        return liveness_once(env) if ns.once else liveness_report(env, ns.as_json)
    if ns._tool == "graph":
        return graph_command(ns)
    if ns._tool == "ledger":
        return ledger_command(ns)
    if ns._tool == "ruling":
        return ruling_command(ns, env)
    return call_tool(ns._tool, ns, env)


if __name__ == "__main__":
    sys.exit(main())
