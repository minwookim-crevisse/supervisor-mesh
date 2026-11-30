"""WO-0062 (adopt1 PF-019): schema-version discipline, so a mixed-version project never reads a newer state.json as
corrupt. (1) SCHEMA_VERSION 2 with one migration from version 1; (2) a fingerprint of every field name and type of
`Doc` and its nested dataclasses, pinned next to the version; (3) a newer file met by an older plugin is its own code
with a message naming both versions and the restart; (4) the update text names the restart of every pane."""

import collections.abc
import hashlib
import json
import sys
import tempfile
import types
import typing
import unittest
from dataclasses import fields, is_dataclass
from enum import Enum
from pathlib import Path
from unittest import mock

from _helpers import ROOT
from test_mesh_state import PM, doc_of, item_in, new_args, req

sys.path.insert(0, str(ROOT))
from mesh import engine, hints, layers, store  # noqa: E402
from mesh.model import SCHEMA_VERSION, Doc, NoArgs, Phase, Proposal, SchemaTooNew, Verb  # noqa: E402

# ---- the pin: change it ONLY together with SCHEMA_VERSION and a migration from the previous version
PINNED_SCHEMA_VERSION = 2
PINNED_FINGERPRINT = "bea0bb88834c6beaea3e2b9d5830e0296210d210c52fdd25bbfdaad0ec3a54e7"

BUMP_MESSAGE = (
    "the state.json schema changed (a field of Doc or of a dataclass nested in it was added, removed, renamed or "
    "retyped, or an enum it stores gained or lost a value) without a schema version bump: raise SCHEMA_VERSION in "
    "mesh/model.py, add the migration from the previous version in mesh/store.py MIGRATIONS, then update "
    "PINNED_SCHEMA_VERSION and PINNED_FINGERPRINT in tests/test_mesh_schema_wo0062.py"
)


def _type_name(tp, seen: dict) -> str:
    """A canonical, address-free spelling of a type hint; every dataclass and enum met is collected into `seen`."""
    if tp is type(None):
        return "None"
    if tp is Ellipsis:  # tuple[X, ...]
        return "..."
    origin = typing.get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        return "Union[" + ",".join(_type_name(a, seen) for a in typing.get_args(tp)) + "]"
    if origin is typing.Literal:
        return "Literal[" + ",".join(json.dumps(a) for a in typing.get_args(tp)) + "]"
    if origin is not None:
        name = "Mapping" if origin in (collections.abc.Mapping, dict) else getattr(origin, "__name__", str(origin))
        return name + "[" + ",".join(_type_name(a, seen) for a in typing.get_args(tp)) + "]"
    if isinstance(tp, type) and is_dataclass(tp):
        if tp.__name__ not in seen:
            seen[tp.__name__] = None  # reserve first: a recursive reference terminates
            hints = typing.get_type_hints(tp)
            seen[tp.__name__] = [[f.name, _type_name(hints[f.name], seen)] for f in fields(tp)]
        return tp.__name__
    if isinstance(tp, type) and issubclass(tp, Enum):
        seen.setdefault(tp.__name__, sorted(str(m.value) for m in tp))
        return tp.__name__
    if isinstance(tp, type):
        return tp.__name__
    raise TypeError(f"unsupported type hint {tp!r}")


def schema_fingerprint(root=Doc) -> tuple[str, dict]:
    seen: dict = {}
    _type_name(root, seen)
    body = json.dumps(seen, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest(), seen


class FingerprintTests(unittest.TestCase):
    def test_the_schema_matches_the_pinned_fingerprint_of_the_pinned_version(self):
        digest, _ = schema_fingerprint()
        self.assertEqual(SCHEMA_VERSION, PINNED_SCHEMA_VERSION, BUMP_MESSAGE)
        self.assertEqual(digest, PINNED_FINGERPRINT, BUMP_MESSAGE)

    def test_every_older_version_has_a_migration(self):
        self.assertEqual(sorted(store.MIGRATIONS), list(range(1, SCHEMA_VERSION)), BUMP_MESSAGE)

    def test_the_fingerprint_sees_nested_dataclasses_and_enums(self):
        _, seen = schema_fingerprint()
        for name in ("Doc", "Item", "Contract", "Scope", "Attempt", "Evidence", "CommandRun", "Proposal", "RePin",
                     "EventProof", "LegacyRow", "Phase", "Verb"):
            self.assertIn(name, seen)
        self.assertIn(["at", "Union[str,None]"], seen["Proposal"])


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mesh_dir = Path(self.tmp.name) / ".mesh"
        self.store = store.Store(self.mesh_dir)
        self.assertTrue(self.store.create())

    def tearDown(self):
        self.tmp.cleanup()

    @property
    def path(self) -> Path:
        return self.mesh_dir / "state.json"

    def write_raw(self, doc: Doc, version: int, *, drop_at: bool = False, extra: dict | None = None) -> None:
        raw = json.loads(store.dump_doc(doc))
        raw["schema_version"] = version
        if drop_at:
            for proposal in raw["proposals"].values():
                proposal.pop("at")
        raw.update(extra or {})
        self.path.write_text(json.dumps(raw), encoding="utf-8")


def _doc_with_proposal(at: str | None) -> Doc:
    proposal = Proposal("P1", 3, "backend", "/clear", "pm-uid", False, at)
    return doc_of(item_in(Phase.READY), proposals={"P1": proposal}, seq=3)


class MigrationTests(StoreCase):
    def test_the_schema_version_is_2(self):
        self.assertEqual(SCHEMA_VERSION, 2)

    def test_a_version_1_file_with_proposal_at_loads_and_is_written_as_version_2(self):
        self.write_raw(_doc_with_proposal("2026-11-30T00:00:00Z"), 1)
        snap = self.store.read()
        self.assertTrue(snap.writable)
        self.assertEqual(snap.doc.proposals["P1"].at, "2026-11-30T00:00:00Z")
        self.assertEqual(json.loads(self.path.read_text())["schema_version"], 1)  # a read never writes
        with self.store.locked() as txn:
            txn.commit(txn.doc)
        raw = json.loads(self.path.read_text())
        self.assertEqual(raw["schema_version"], 2)
        self.assertEqual(raw["proposals"]["P1"]["at"], "2026-11-30T00:00:00Z")

    def test_a_version_1_file_without_proposal_at_loads_with_the_proposal_expired(self):
        self.write_raw(_doc_with_proposal(None), 1, drop_at=True)
        snap = self.store.read()
        self.assertTrue(snap.writable)
        self.assertIsNone(snap.doc.proposals["P1"].at)  # WO-0049 (D141): no `at` counts as expired
        self.assertEqual(snap.doc.items["WO-0001"].phase, Phase.READY)
        with self.store.locked() as txn:
            txn.commit(txn.doc)
        self.assertEqual(json.loads(self.path.read_text())["schema_version"], 2)

    def test_the_migration_is_strict_an_unknown_field_in_a_version_1_file_is_still_corrupt(self):
        self.write_raw(_doc_with_proposal(None), 1, extra={"from_nowhere": 1})
        with self.assertRaises(store.StateCorrupt):
            self.store.read()

    def test_a_version_without_a_migration_is_still_corrupt(self):
        self.write_raw(doc_of(item_in(Phase.READY)), 0)
        with self.assertRaises(store.StateCorrupt):
            self.store.read()


NEWER = SCHEMA_VERSION + 1  # a file NEWER than this plugin: the DoD's "v2 file met by a v1 reader", one step up
NEW_CODE = "schema_newer_than_plugin"


class NewerSchemaTests(StoreCase):
    def assert_names_both_versions_and_the_restart(self, exc: SchemaTooNew) -> None:
        text = f"{exc} {exc.hint or ''}"
        self.assertIn(f"schema {NEWER}", text)
        self.assertIn(f"schema {SCHEMA_VERSION}", text)
        self.assertIn("restart this pane's Claude session (the MCP server keeps the version it started with)", text)
        self.assertIn("then retry", text)

    def test_the_newer_schema_error_has_its_own_code(self):
        self.assertEqual(SchemaTooNew.code, NEW_CODE)
        self.assertNotEqual(SchemaTooNew.code, store.StateCorrupt.code)

    def test_reads_stay_possible_and_a_write_is_refused_with_both_versions_and_the_restart(self):
        self.write_raw(doc_of(item_in(Phase.READY)), NEWER, extra={"from_the_future": {"x": 1}})
        before = self.path.read_bytes()
        snap = self.store.read()
        self.assertFalse(snap.writable)
        self.assertIn("WO-0001", snap.doc.items)
        with self.assertRaises(SchemaTooNew) as caught, self.store.locked() as txn:
            txn.commit(txn.doc)
        self.assert_names_both_versions_and_the_restart(caught.exception)
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_newer_file_this_plugin_cannot_even_read_is_the_new_code_not_state_corrupt(self):
        self.write_raw(doc_of(item_in(Phase.READY)), NEWER)
        raw = json.loads(self.path.read_text())
        raw["items"]["WO-0001"]["phase"] = "a_phase_from_the_future"
        raw["items"]["WO-0001"]["state"] = "a_phase_from_the_future"
        self.path.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises(SchemaTooNew) as caught:
            self.store.read()
        self.assert_names_both_versions_and_the_restart(caught.exception)

    def test_the_tool_error_carries_the_new_code_and_the_message(self):
        self.write_raw(doc_of(item_in(Phase.READY)), NEWER)

        def write_tool(ctx, args):
            with self.store.locked() as txn:
                txn.commit(txn.doc)
            return {}

        with mock.patch.object(layers, "once_per_request", lambda ctx, **kw: ctx):
            result = layers.tool_layer("some_write", NoArgs, write_tool)(None, {})
        self.assertFalse(result.ok)
        error = result.data["error"]
        self.assertEqual(error["code"], NEW_CODE)
        text = f"{error['message']} {error.get('hint', '')}"
        self.assertIn(f"schema {NEWER}", text)
        self.assertIn("restart this pane's Claude session", text)

    def test_a_verb_through_the_engine_is_refused_with_the_new_code(self):
        self.write_raw(doc_of(item_in(Phase.READY)), NEWER)
        before = self.path.read_bytes()
        with self.assertRaises(SchemaTooNew) as caught:
            engine.Engine(self.store).execute(req(Verb.NEW, PM, new_args()))
        self.assertEqual(caught.exception.code, NEW_CODE)
        self.assert_names_both_versions_and_the_restart(caught.exception)
        self.assertEqual(caught.exception.hint, hints.SCHEMA_RESTART)
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_work_verb_tool_error_carries_the_code_both_versions_and_the_restart_hint(self):
        self.write_raw(doc_of(item_in(Phase.READY)), NEWER)
        before = self.path.read_bytes()

        def work_new(ctx, args):
            engine.Engine(self.store).execute(req(Verb.NEW, PM, new_args()))
            return {}

        with mock.patch.object(layers, "once_per_request", lambda ctx, **kw: ctx):
            result = layers.tool_layer("work_new", NoArgs, work_new)(None, {})
        self.assertFalse(result.ok)
        error = result.data["error"]
        self.assertEqual(error["code"], NEW_CODE)
        self.assertIn(f"schema {NEWER}", error["message"])
        self.assertIn(f"schema {SCHEMA_VERSION}", error["message"])
        self.assertIn("restart this pane's Claude session", error["message"])
        self.assertEqual(error.get("hint"), hints.SCHEMA_RESTART)
        self.assertEqual(self.path.read_bytes(), before)


UPDATE_TEXT = ("/exit", "projmux agent resume uid:<agent uid>", "every pane", "keeps the old")


class UpdateTextTests(unittest.TestCase):
    def check(self, rel: str) -> None:
        text = (ROOT / rel).read_text(encoding="utf-8")
        for needle in ("claude plugin update", *UPDATE_TEXT):
            self.assertTrue(needle in text, f"{rel} does not say {needle!r}")

    def test_the_readme_update_paragraph_names_the_restart_of_every_pane(self):
        self.check("README.md")

    def test_the_init_skill_names_the_restart_of_every_pane(self):
        self.check("skills/init/SKILL.md")


if __name__ == "__main__":
    unittest.main()
