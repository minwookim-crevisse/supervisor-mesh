"""WO-0056: the PM pin rules (D109, D114, D117, D120) moved into `mesh/pin.py`, with no change in behaviour.

`CAPTURES` holds LITERALS captured at the base commit (5f47807), before the move: for each pin case, what four paths
answered and wrote. The paths are the operator-event hook (`cli.record_event`, in process), mesh_init (a dry run, then
apply), a PM verb (`work_new`) and `mesh_status`. Every path runs in process, with the production identity resolver
(`identity.PaneCaller`) over the FAKE projmux / tmux on PATH, a fixed clock and fixed uids. Absolute temp paths are
replaced by `<tmp>` before comparing; state.json is compared as the sha256 of its bytes (so scrubbed). Never
recompute these literals from the code under test.
`PinInterfaceTests` covers the module's own interface: a verdict and the handover transition."""

import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import ROOT, slow  # noqa: E402
from _mesh_fakes import Fakes, projmux_host  # noqa: E402

sys.path.insert(0, str(ROOT))
from mesh import cli, identity, tools  # noqa: E402
from mesh.store import Store  # noqa: E402

CLOCK = "2026-11-18T00:00:00Z"
STAMP = "2026-11-18T00:00:00.000Z"  # the transcript entry time (D123: at or after the record time minus 5 s)
NEW = {"goal": "g", "done_criteria": ["x"], "role": "backend", "type": "feature"}
STATUS_KEYS = ("identity", "pm", "pm_session", "next")
PROMPT = "approve /config"

# case -> (agents [(uid, role, phase, pane, tmux id)], pinned uid, caller pane, hook prompt, re-pin prompt recorded
# before the mesh_init / verb / status paths, popup mode, projmux exit scripts)
CASES = {
    "no_pin": (
        [("pm-uid", "pm", "Running", "pane-pm", "%1"), ("be-uid", "backend", "Running", "pane-be", None)],
        None, "pane-pm", PROMPT, None, "right", {},
    ),
    "pinned_self": (
        [("pm-uid", "pm", "Running", "pane-pm", "%1"), ("be-uid", "backend", "Running", "pane-be", None)],
        "pm-uid", "pane-pm", PROMPT, None, "right", {},
    ),
    "other_running": (  # the pinned agent runs on, its role=pm label removed: one live role=pm agent (the caller)
        [("pm-uid", None, "Running", "pane-pm", "%1"), ("pm2-uid", "pm", "Running", "pane-pm2", "%5")],
        "pm-uid", "pane-pm2", PROMPT, None, "right", {},
    ),
    "other_offline": (
        [("pm-uid", "pm", "Stopped", "pane-pm", "%1"), ("pm2-uid", "pm", "Running", "pane-pm2", "%5")],
        "pm-uid", "pane-pm2", PROMPT, None, "right", {},
    ),
    "other_absent": (
        [("pm2-uid", "pm", "Running", "pane-pm2", "%5")],
        "pm-uid", "pane-pm2", PROMPT, None, "right", {},
    ),
    "two_live": (
        [("pm-uid", "pm", "Running", "pane-pm", "%1"), ("pm2-uid", "pm", "Running", "pane-pm2", "%5")],
        "pm-uid", "pane-pm", PROMPT, None, "right", {},
    ),
    "repin_self": (
        [("pm-uid", "pm", "Stopped", "pane-pm", "%1"), ("pm2-uid", "pm", "Running", "pane-pm2", "%5")],
        "pm-uid", "pane-pm2", "re-pin pm2-uid", "re-pin pm2-uid", "right", {},
    ),
    "repin_self_pinned_running": (  # D114: the pinned agent (unlabelled) is still Running
        [("pm-uid", None, "Running", "pane-pm", "%1"), ("pm2-uid", "pm", "Running", "pane-pm2", "%5")],
        "pm-uid", "pane-pm2", "re-pin pm2-uid", "re-pin pm2-uid", "right", {},
    ),
    "repin_other_uid": (
        [("pm-uid", "pm", "Stopped", "pane-pm", "%1"), ("pm2-uid", "pm", "Running", "pane-pm2", "%5")],
        "pm-uid", "pane-pm2", "re-pin pm3-uid", "re-pin pm3-uid", "right", {},
    ),
    "repin_code_refused": (
        [("pm-uid", "pm", "Stopped", "pane-pm", "%1"), ("pm2-uid", "pm", "Running", "pane-pm2", "%5")],
        "pm-uid", "pane-pm2", "re-pin pm2-uid", "re-pin pm2-uid", "wrong", {},
    ),
    "projmux_unavailable": (
        [("pm-uid", "pm", "Running", "pane-pm", "%1")],
        "pm-uid", "pane-pm", PROMPT, None, "right",
        {"projmux get panes -A": 1, "projmux get agents -o": 1},
    ),
    "projmux_session_unavailable": (  # D120: identity resolves; the live-session lookup (describe agent) fails
        [("pm-uid", "pm", "Running", "pane-pm", "%1")],
        "pm-uid", "pane-pm", PROMPT, None, "right",
        {"projmux describe agent uid:pm-uid": 1},
    ),
}  # fmt: skip
PATHS = ("hook", "mesh_init", "work_new", "mesh_status")


class PinRun:
    """One case on one path, in a fresh temp project."""

    def __init__(self, tmp: Path, case: str):
        self.tmp = tmp
        self.root = tmp / "proj"
        self.root.mkdir()
        self.home = tmp / "home"
        self.home.mkdir()
        self.fakes = Fakes(tmp / "fakes")
        self.store = Store(self.root / ".mesh")
        agents, pinned, self.pane, self.prompt, self.repin, self.popup, self.exits = CASES[case]
        for uid, role, phase, pane, tmux_id in agents:
            self.fakes.agent(uid, role, self.root, phase=phase, pane=pane, tmux_id=tmux_id)
            self.fakes.claude_session(uid, f"s-{uid}", self.transcript_path(f"s-{uid}"))
        self.store.create()
        with self.store.locked() as txn:
            txn.commit(replace(txn.doc, pm_uid=pinned))
        self.n = 0

    def env(self) -> dict:
        base = {"PATH": "/usr/bin:/bin", "HOME": str(self.home), "LANG": "C.UTF-8"}
        base["CLAUDE_PROJECT_DIR"] = str(self.root)
        return self.fakes.env(base, **{identity.PANE_VAR: self.pane})

    def transcript_path(self, session: str) -> Path:
        slug = re.sub(r"[^A-Za-z0-9]", "-", str(self.root))
        return self.home / ".claude" / "projects" / slug / f"{session}.jsonl"

    def session(self) -> str:
        agent = next(p for p in self.fakes.load()["panes"] if p["metadata"]["uid"] == self.pane)
        return "s-" + agent["status"]["activation"]["agentUID"]

    def hook(self, prompt: str) -> dict:
        session = self.session()
        path = self.transcript_path(session)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.n += 1
        entry = {
            "type": "user", "uuid": f"u-{self.n}", "sessionId": session, "timestamp": STAMP, "isMeta": False,
            "origin": {"kind": "human"}, "message": {"role": "user", "content": prompt},
        }  # fmt: skip
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        payload = {
            "hook_event_name": "UserPromptSubmit",
            "session_id": session,
            "prompt": prompt,
            "transcript_path": str(path),
            "cwd": str(self.root),
        }
        out = io.StringIO()
        with mock.patch.object(tools, "utc_now", lambda: CLOCK), contextlib.redirect_stdout(out):
            code = cli.record_event(self.env(), io.StringIO(json.dumps(payload)))
        return {"exit": code, "stdout": out.getvalue()}

    def call(self, name: str, args: dict) -> dict:
        ctx = tools.Context.for_project(self.root, self.env(), clock=lambda: CLOCK, host=projmux_host(self.env()))
        return tools.call(ctx, name, args).data

    def run(self, path: str) -> dict:
        self.fakes.set(popup=self.popup)
        if path != "hook" and self.repin:
            self.hook(self.repin)
        if self.exits:
            self.fakes.set(exit=self.exits)
        if path == "hook":
            result = self.hook(self.prompt)
        elif path == "mesh_init":
            dry = self.call("mesh_init", {"stack": "none"})
            plan = dry.get("plan_id")
            applied = self.call("mesh_init", {"stack": "none", "apply": True, "plan_id": plan})
            result = {"dry_ok": dry.get("ok", True), "apply": self.outcome(applied)}
        elif path == "work_new":
            result = self.outcome(self.call("work_new", NEW))
        else:
            data = self.call("mesh_status", {})
            result = {k: data.get(k) for k in STATUS_KEYS}
        popups = len(self.fakes.calls("tmux", "-L", "projmux", "display-popup"))
        return self.scrub({"result": result, "popups": popups, **self.files()})

    @staticmethod
    def outcome(data: dict) -> dict:
        if "error" in data:
            return {"ok": data.get("ok"), "error": data["error"]}
        return {"ok": data.get("ok", True), **({"applied": data["applied"]} if "applied" in data else {})}

    def files(self) -> dict:
        mesh = self.root / ".mesh"
        doc = self.store.read().doc
        state = (mesh / "state.json").read_text(encoding="utf-8")
        return {
            "pm_uid": doc.pm_uid,
            "pm_repin": None if doc.pm_repin is None else [doc.pm_repin.event_id, doc.pm_repin.agent_uid],
            "state_sha256": hashlib.sha256(self.scrub_text(state).encode()).hexdigest(),
            "events": self.lines(mesh / "events.jsonl"),
            "refusals": self.lines(mesh / "refusals.jsonl"),
        }

    @staticmethod
    def lines(path: Path) -> list[str]:
        return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []

    def scrub_text(self, text: str) -> str:
        for real in {str(self.tmp), os.path.realpath(self.tmp)}:
            text = text.replace(real, "<tmp>")
        return text

    def scrub(self, value):
        return json.loads(self.scrub_text(json.dumps(value, sort_keys=True, ensure_ascii=False)))


def capture(case: str, path: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        return PinRun(Path(tmp), case).run(path)


# Captured at the base commit 5f47807 by the WO-0056 capture script (kept outside the repo): literals, never
# recomputed from the code under test
CAPTURES: dict = {}
CAPTURES['no_pin'] = (
    {'hook': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "pm_not_pinned", "type": "hook_error"}'],
              'pm_repin': None,
              'pm_uid': None,
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': '80274e77d57de35dad0808995b3b696b3ff43cb9278c8c2badcbb1e809b16e53'},
     'mesh_init': {'events': [],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': [],
                   'result': {'apply': {'applied': True, 'ok': True}, 'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': [],
                     'pm_repin': None,
                     'pm_uid': None,
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': None, 'uid': None},
                                'pm_session': {'context': 'unknown', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '80274e77d57de35dad0808995b3b696b3ff43cb9278c8c2badcbb1e809b16e53'},
     'work_new': {'events': [],
                  'pm_repin': None,
                  'pm_uid': None,
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "this project\'s state.json has no '
                               'pinned PM (D109): the operator has the PM run mesh_init (dry run, then apply) from '
                               'the PM pane to pin it: no verbs (rule: pm_not_pinned)", "item_id": null, "row_id": '
                               'null, "rule": "pm_not_pinned", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': "this project's state.json has no pinned PM (D109): the operator "
                                                  'has the PM run mesh_init (dry run, then apply) from the PM pane '
                                                  'to pin it: no verbs (rule: pm_not_pinned)',
                                       'reason': 'unknown_caller',
                                       'rule': 'pm_not_pinned'},
                             'ok': False},
                  'state_sha256': '80274e77d57de35dad0808995b3b696b3ff43cb9278c8c2badcbb1e809b16e53'}}
)
CAPTURES['pinned_self'] = (
    {'hook': {'events': ['{"agent_uid": "pm-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, "text": '
                         '"approve /config", "type": "operator"}'],
              'pm_repin': None,
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': 'c2e7c4f0f660010b2eddf51932c10592e711907d898128c995e3273a43b7c364'},
     'mesh_init': {'events': [],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': [],
                   'result': {'apply': {'applied': True, 'ok': True}, 'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': [],
                     'pm_repin': None,
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': True, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'same', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'work_new': {'events': [],
                  'pm_repin': None,
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': [],
                  'result': {'ok': True},
                  'state_sha256': 'bb248f291298a219d1484f7e7dfade98549a45cb4d0b6cb5b1d0a4c6c80531d9'}}
)
CAPTURES['other_running'] = (
    {'hook': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "not_pinned_pm", "type": "hook_error"}'],
              'pm_repin': None,
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_init': {'events': [],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': ['{"actor": null, "actor_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", '
                                '"caller_kind": "pm", "code": "caller_not_pm", "detail": "mesh_init apply: this pane '
                                'is not the pinned PM (D109). To move the pin: stop the pinned PM, the operator '
                                "types `re-pin <this agent's uid>` in this pane, then this PM runs mesh_init apply "
                                'and the operator confirms the popup code (D114) (rule: not_pinned_pm)", "item_id": '
                                'null, "row_id": null, "rule": "not_pinned_pm", "subject": "mesh_init"}'],
                   'result': {'apply': {'error': {'code': 'refused',
                                                  'message': 'mesh_init apply: this pane is not the pinned PM '
                                                             '(D109). To move the pin: stop the pinned PM, the '
                                                             "operator types `re-pin <this agent's uid>` in this "
                                                             'pane, then this PM runs mesh_init apply and the '
                                                             'operator confirms the popup code (D114) (rule: '
                                                             'not_pinned_pm)',
                                                  'reason': 'caller_not_pm',
                                                  'rule': 'not_pinned_pm'},
                                        'ok': False},
                              'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': [],
                     'pm_repin': None,
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': True, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'same', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'work_new': {'events': [],
                  'pm_repin': None,
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "this pane is not the pinned PM '
                               '(D109). To move the pin: stop the pinned PM, the operator types `re-pin <this '
                               "agent's uid>` in this pane, then this PM runs mesh_init apply and the operator "
                               'confirms the popup code (D114): no verbs (rule: not_pinned_pm)", "item_id": null, '
                               '"row_id": null, "rule": "not_pinned_pm", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'this pane is not the pinned PM (D109). To move the pin: stop the '
                                                  "pinned PM, the operator types `re-pin <this agent's uid>` in this "
                                                  'pane, then this PM runs mesh_init apply and the operator confirms '
                                                  'the popup code (D114): no verbs (rule: not_pinned_pm)',
                                       'reason': 'unknown_caller',
                                       'rule': 'not_pinned_pm'},
                             'ok': False},
                  'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'}}
)
CAPTURES['other_offline'] = (
    {'hook': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "not_pinned_pm", "type": "hook_error"}'],
              'pm_repin': None,
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_init': {'events': [],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': ['{"actor": null, "actor_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", '
                                '"caller_kind": "pm", "code": "caller_not_pm", "detail": "mesh_init apply: this pane '
                                'is not the pinned PM (D109). To move the pin: stop the pinned PM, the operator '
                                "types `re-pin <this agent's uid>` in this pane, then this PM runs mesh_init apply "
                                'and the operator confirms the popup code (D114) (rule: not_pinned_pm)", "item_id": '
                                'null, "row_id": null, "rule": "not_pinned_pm", "subject": "mesh_init"}'],
                   'result': {'apply': {'error': {'code': 'refused',
                                                  'message': 'mesh_init apply: this pane is not the pinned PM '
                                                             '(D109). To move the pin: stop the pinned PM, the '
                                                             "operator types `re-pin <this agent's uid>` in this "
                                                             'pane, then this PM runs mesh_init apply and the '
                                                             'operator confirms the popup code (D114) (rule: '
                                                             'not_pinned_pm)',
                                                  'reason': 'caller_not_pm',
                                                  'rule': 'not_pinned_pm'},
                                        'ok': False},
                              'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': [],
                     'pm_repin': None,
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'pm.resume',
                                          'operator_only': False,
                                          'text': 'the pinned PM agent pm-uid is offline. First, resume it (it keeps '
                                                  "the PM's context): close the other PM pane, then run `projmux "
                                                  'agent resume uid:pm-uid`; resume only after the other PM pane is '
                                                  'closed (two agents on one Claude session were observed on '
                                                  '2026-11-21), never while a live agent already runs that session. '
                                                  'Second, only if it cannot be resumed, re-pin to this agent (uid '
                                                  'pm2-uid): 1. type `re-pin pm2-uid` in this pane; 2. right after '
                                                  'it, with no other prompt in between, ask the PM to run mesh_init '
                                                  'apply; 3. type the popup code'},
                                         {'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': False, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'unknown', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'work_new': {'events': [],
                  'pm_repin': None,
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "this pane is not the pinned PM '
                               "(D109). the pinned PM agent is offline. First, resume it (it keeps the PM's "
                               'context): close the other PM pane, then run `projmux agent resume uid:<pinned uid>`; '
                               'resume only after the other PM pane is closed (two agents on one Claude session were '
                               'observed on 2026-11-21), never while a live agent already runs that session. Second, '
                               'only if it cannot be resumed, re-pin to this agent: 1. type `re-pin <your agent '
                               'uid>` in this pane; 2. right after it, with no other prompt in between, ask the PM '
                               'to run mesh_init apply; 3. type the popup code; your agent uid is in mesh_status '
                               'next: no verbs (rule: not_pinned_pm)", "item_id": null, "row_id": null, "rule": '
                               '"not_pinned_pm", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'this pane is not the pinned PM (D109). the pinned PM agent is '
                                                  "offline. First, resume it (it keeps the PM's context): close the "
                                                  'other PM pane, then run `projmux agent resume uid:<pinned uid>`; '
                                                  'resume only after the other PM pane is closed (two agents on one '
                                                  'Claude session were observed on 2026-11-21), never while a live '
                                                  'agent already runs that session. Second, only if it cannot be '
                                                  'resumed, re-pin to this agent: 1. type `re-pin <your agent uid>` '
                                                  'in this pane; 2. right after it, with no other prompt in between, '
                                                  'ask the PM to run mesh_init apply; 3. type the popup code; your '
                                                  'agent uid is in mesh_status next: no verbs (rule: not_pinned_pm)',
                                       'reason': 'unknown_caller',
                                       'rule': 'not_pinned_pm'},
                             'ok': False},
                  'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'}}
)
CAPTURES['other_absent'] = (
    {'hook': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "not_pinned_pm", "type": "hook_error"}'],
              'pm_repin': None,
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_init': {'events': [],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': ['{"actor": null, "actor_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", '
                                '"caller_kind": "pm", "code": "caller_not_pm", "detail": "mesh_init apply: this pane '
                                'is not the pinned PM (D109). To move the pin: stop the pinned PM, the operator '
                                "types `re-pin <this agent's uid>` in this pane, then this PM runs mesh_init apply "
                                'and the operator confirms the popup code (D114) (rule: not_pinned_pm)", "item_id": '
                                'null, "row_id": null, "rule": "not_pinned_pm", "subject": "mesh_init"}'],
                   'result': {'apply': {'error': {'code': 'refused',
                                                  'message': 'mesh_init apply: this pane is not the pinned PM '
                                                             '(D109). To move the pin: stop the pinned PM, the '
                                                             "operator types `re-pin <this agent's uid>` in this "
                                                             'pane, then this PM runs mesh_init apply and the '
                                                             'operator confirms the popup code (D114) (rule: '
                                                             'not_pinned_pm)',
                                                  'reason': 'caller_not_pm',
                                                  'rule': 'not_pinned_pm'},
                                        'ok': False},
                              'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': [],
                     'pm_repin': None,
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': False, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'unknown', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'work_new': {'events': [],
                  'pm_repin': None,
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "this pane is not the pinned PM '
                               '(D109). To move the pin: stop the pinned PM, the operator types `re-pin <this '
                               "agent's uid>` in this pane, then this PM runs mesh_init apply and the operator "
                               'confirms the popup code (D114): no verbs (rule: not_pinned_pm)", "item_id": null, '
                               '"row_id": null, "rule": "not_pinned_pm", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'this pane is not the pinned PM (D109). To move the pin: stop the '
                                                  "pinned PM, the operator types `re-pin <this agent's uid>` in this "
                                                  'pane, then this PM runs mesh_init apply and the operator confirms '
                                                  'the popup code (D114): no verbs (rule: not_pinned_pm)',
                                       'reason': 'unknown_caller',
                                       'rule': 'not_pinned_pm'},
                             'ok': False},
                  'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'}}
)
CAPTURES['two_live'] = (
    {'hook': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "pm_ambiguous", "type": "hook_error"}'],
              'pm_repin': None,
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_init': {'events': [],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                                '"unknown", "code": "caller_not_pm", "detail": "mesh_init is a PM tool; more than '
                                'one live role=pm agent in this project (D109): the operator removes the role=pm '
                                'label from every agent but the PM (or stops it), then retry (rule: pm_ambiguous)", '
                                '"item_id": null, "row_id": null, "rule": "pm_ambiguous", "subject": "mesh_init"}'],
                   'result': {'apply': {'error': {'code': 'refused',
                                                  'message': 'mesh_init is a PM tool; more than one live role=pm '
                                                             'agent in this project (D109): the operator removes the '
                                                             'role=pm label from every agent but the PM (or stops '
                                                             'it), then retry (rule: pm_ambiguous)',
                                                  'reason': 'caller_not_pm',
                                                  'rule': 'pm_ambiguous'},
                                        'ok': False},
                              'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': [],
                     'pm_repin': None,
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': True, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'same', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'work_new': {'events': [],
                  'pm_repin': None,
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "more than one live role=pm agent in '
                               'this project (D109): the operator removes the role=pm label from every agent but the '
                               'PM (or stops it), then retry: no verbs (rule: pm_ambiguous)", "item_id": null, '
                               '"row_id": null, "rule": "pm_ambiguous", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'more than one live role=pm agent in this project (D109): the '
                                                  'operator removes the role=pm label from every agent but the PM '
                                                  '(or stops it), then retry: no verbs (rule: pm_ambiguous)',
                                       'reason': 'unknown_caller',
                                       'rule': 'pm_ambiguous'},
                             'ok': False},
                  'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'}}
)
CAPTURES['repin_self'] = (
    {'hook': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                         '"text": "re-pin pm2-uid", "type": "operator"}'],
              'pm_repin': ['ev-000001', 'pm2-uid'],
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'},
     'mesh_init': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                              '"text": "re-pin pm2-uid", "type": "operator"}'],
                   'pm_repin': None,
                   'pm_uid': 'pm2-uid',
                   'popups': 1,
                   'refusals': [],
                   'result': {'apply': {'applied': True, 'ok': True}, 'dry_ok': True},
                   'state_sha256': '6956face3d78f17c6007088a17b86f52bfa05abce3d4ca549a59c8e065e772d7'},
     'mesh_status': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                                '"text": "re-pin pm2-uid", "type": "operator"}'],
                     'pm_repin': ['ev-000001', 'pm2-uid'],
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'pm.resume',
                                          'operator_only': False,
                                          'text': 'the pinned PM agent pm-uid is offline. First, resume it (it keeps '
                                                  "the PM's context): close the other PM pane, then run `projmux "
                                                  'agent resume uid:pm-uid`; resume only after the other PM pane is '
                                                  'closed (two agents on one Claude session were observed on '
                                                  '2026-11-21), never while a live agent already runs that session. '
                                                  'Second, only if it cannot be resumed, re-pin to this agent (uid '
                                                  'pm2-uid): 1. type `re-pin pm2-uid` in this pane; 2. right after '
                                                  'it, with no other prompt in between, ask the PM to run mesh_init '
                                                  'apply; 3. type the popup code'},
                                         {'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': False, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'unknown', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'},
     'work_new': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                             '"text": "re-pin pm2-uid", "type": "operator"}'],
                  'pm_repin': ['ev-000001', 'pm2-uid'],
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "this pane is not the pinned PM '
                               "(D109). the pinned PM agent is offline. First, resume it (it keeps the PM's "
                               'context): close the other PM pane, then run `projmux agent resume uid:<pinned uid>`; '
                               'resume only after the other PM pane is closed (two agents on one Claude session were '
                               'observed on 2026-11-21), never while a live agent already runs that session. Second, '
                               'only if it cannot be resumed, re-pin to this agent: 1. type `re-pin <your agent '
                               'uid>` in this pane; 2. right after it, with no other prompt in between, ask the PM '
                               'to run mesh_init apply; 3. type the popup code; your agent uid is in mesh_status '
                               'next: no verbs (rule: not_pinned_pm)", "item_id": null, "row_id": null, "rule": '
                               '"not_pinned_pm", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'this pane is not the pinned PM (D109). the pinned PM agent is '
                                                  "offline. First, resume it (it keeps the PM's context): close the "
                                                  'other PM pane, then run `projmux agent resume uid:<pinned uid>`; '
                                                  'resume only after the other PM pane is closed (two agents on one '
                                                  'Claude session were observed on 2026-11-21), never while a live '
                                                  'agent already runs that session. Second, only if it cannot be '
                                                  'resumed, re-pin to this agent: 1. type `re-pin <your agent uid>` '
                                                  'in this pane; 2. right after it, with no other prompt in between, '
                                                  'ask the PM to run mesh_init apply; 3. type the popup code; your '
                                                  'agent uid is in mesh_status next: no verbs (rule: not_pinned_pm)',
                                       'reason': 'unknown_caller',
                                       'rule': 'not_pinned_pm'},
                             'ok': False},
                  'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'}}
)
CAPTURES['repin_self_pinned_running'] = (
    {'hook': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                         '"text": "re-pin pm2-uid", "type": "operator"}'],
              'pm_repin': ['ev-000001', 'pm2-uid'],
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'},
     'mesh_init': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                              '"text": "re-pin pm2-uid", "type": "operator"}'],
                   'pm_repin': ['ev-000001', 'pm2-uid'],
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': ['{"actor": null, "actor_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", '
                                '"caller_kind": "pm", "code": "re_pin_refused", "detail": "the pinned PM agent is '
                                'still Running (D114): stop it first, then re-run mesh_init apply", "item_id": null, '
                                '"row_id": null, "rule": null, "subject": "mesh_init"}'],
                   'result': {'apply': {'error': {'code': 'refused',
                                                  'message': 'the pinned PM agent is still Running (D114): stop it '
                                                             'first, then re-run mesh_init apply',
                                                  'reason': 're_pin_refused'},
                                        'ok': False},
                              'dry_ok': True},
                   'state_sha256': '9f1dd5436564d60ae2e6267b1e686b054d11bb023b70a43b9ffe04b4093f26b1'},
     'mesh_status': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                                '"text": "re-pin pm2-uid", "type": "operator"}'],
                     'pm_repin': ['ev-000001', 'pm2-uid'],
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': True, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'reset', 'since_event': None, 'unused_events': 1}},
                     'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'},
     'work_new': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                             '"text": "re-pin pm2-uid", "type": "operator"}'],
                  'pm_repin': ['ev-000001', 'pm2-uid'],
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "this pane is not the pinned PM '
                               '(D109). To move the pin: stop the pinned PM, the operator types `re-pin <this '
                               "agent's uid>` in this pane, then this PM runs mesh_init apply and the operator "
                               'confirms the popup code (D114): no verbs (rule: not_pinned_pm)", "item_id": null, '
                               '"row_id": null, "rule": "not_pinned_pm", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'this pane is not the pinned PM (D109). To move the pin: stop the '
                                                  "pinned PM, the operator types `re-pin <this agent's uid>` in this "
                                                  'pane, then this PM runs mesh_init apply and the operator confirms '
                                                  'the popup code (D114): no verbs (rule: not_pinned_pm)',
                                       'reason': 'unknown_caller',
                                       'rule': 'not_pinned_pm'},
                             'ok': False},
                  'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'}}
)
CAPTURES['repin_other_uid'] = (
    {'hook': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "re_pin_not_self", "type": "hook_error"}'],
              'pm_repin': None,
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_init': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "re_pin_not_self", "type": "hook_error"}'],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': ['{"actor": null, "actor_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", '
                                '"caller_kind": "pm", "code": "caller_not_pm", "detail": "mesh_init apply: this pane '
                                'is not the pinned PM (D109). To move the pin: stop the pinned PM, the operator '
                                "types `re-pin <this agent's uid>` in this pane, then this PM runs mesh_init apply "
                                'and the operator confirms the popup code (D114) (rule: not_pinned_pm)", "item_id": '
                                'null, "row_id": null, "rule": "not_pinned_pm", "subject": "mesh_init"}'],
                   'result': {'apply': {'error': {'code': 'refused',
                                                  'message': 'mesh_init apply: this pane is not the pinned PM '
                                                             '(D109). To move the pin: stop the pinned PM, the '
                                                             "operator types `re-pin <this agent's uid>` in this "
                                                             'pane, then this PM runs mesh_init apply and the '
                                                             'operator confirms the popup code (D114) (rule: '
                                                             'not_pinned_pm)',
                                                  'reason': 'caller_not_pm',
                                                  'rule': 'not_pinned_pm'},
                                        'ok': False},
                              'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "re_pin_not_self", "type": "hook_error"}'],
                     'pm_repin': None,
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'pm.resume',
                                          'operator_only': False,
                                          'text': 'the pinned PM agent pm-uid is offline. First, resume it (it keeps '
                                                  "the PM's context): close the other PM pane, then run `projmux "
                                                  'agent resume uid:pm-uid`; resume only after the other PM pane is '
                                                  'closed (two agents on one Claude session were observed on '
                                                  '2026-11-21), never while a live agent already runs that session. '
                                                  'Second, only if it cannot be resumed, re-pin to this agent (uid '
                                                  'pm2-uid): 1. type `re-pin pm2-uid` in this pane; 2. right after '
                                                  'it, with no other prompt in between, ask the PM to run mesh_init '
                                                  'apply; 3. type the popup code'},
                                         {'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': False, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'unknown', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'work_new': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "re_pin_not_self", "type": "hook_error"}'],
                  'pm_repin': None,
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "this pane is not the pinned PM '
                               "(D109). the pinned PM agent is offline. First, resume it (it keeps the PM's "
                               'context): close the other PM pane, then run `projmux agent resume uid:<pinned uid>`; '
                               'resume only after the other PM pane is closed (two agents on one Claude session were '
                               'observed on 2026-11-21), never while a live agent already runs that session. Second, '
                               'only if it cannot be resumed, re-pin to this agent: 1. type `re-pin <your agent '
                               'uid>` in this pane; 2. right after it, with no other prompt in between, ask the PM '
                               'to run mesh_init apply; 3. type the popup code; your agent uid is in mesh_status '
                               'next: no verbs (rule: not_pinned_pm)", "item_id": null, "row_id": null, "rule": '
                               '"not_pinned_pm", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'this pane is not the pinned PM (D109). the pinned PM agent is '
                                                  "offline. First, resume it (it keeps the PM's context): close the "
                                                  'other PM pane, then run `projmux agent resume uid:<pinned uid>`; '
                                                  'resume only after the other PM pane is closed (two agents on one '
                                                  'Claude session were observed on 2026-11-21), never while a live '
                                                  'agent already runs that session. Second, only if it cannot be '
                                                  'resumed, re-pin to this agent: 1. type `re-pin <your agent uid>` '
                                                  'in this pane; 2. right after it, with no other prompt in between, '
                                                  'ask the PM to run mesh_init apply; 3. type the popup code; your '
                                                  'agent uid is in mesh_status next: no verbs (rule: not_pinned_pm)',
                                       'reason': 'unknown_caller',
                                       'rule': 'not_pinned_pm'},
                             'ok': False},
                  'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'}}
)
CAPTURES['repin_code_refused'] = (
    {'hook': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                         '"text": "re-pin pm2-uid", "type": "operator"}'],
              'pm_repin': ['ev-000001', 'pm2-uid'],
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'},
     'mesh_init': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                              '"text": "re-pin pm2-uid", "type": "operator"}'],
                   'pm_repin': ['ev-000001', 'pm2-uid'],
                   'pm_uid': 'pm-uid',
                   'popups': 1,
                   'refusals': ['{"actor": null, "actor_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", '
                                '"caller_kind": "pm", "code": "confirm_failed", "detail": "the operator did not '
                                "confirm the one-time code in the PM pane's popup (wrong); ask them to retry "
                                '(D113)", "item_id": null, "row_id": null, "rule": null, "subject": "mesh_init"}'],
                   'result': {'apply': {'error': {'code': 'refused',
                                                  'message': 'the operator did not confirm the one-time code in the '
                                                             "PM pane's popup (wrong); ask them to retry (D113)",
                                                  'reason': 'confirm_failed'},
                                        'ok': False},
                              'dry_ok': True},
                   'state_sha256': '9f1dd5436564d60ae2e6267b1e686b054d11bb023b70a43b9ffe04b4093f26b1'},
     'mesh_status': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                                '"text": "re-pin pm2-uid", "type": "operator"}'],
                     'pm_repin': ['ev-000001', 'pm2-uid'],
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'pm.resume',
                                          'operator_only': False,
                                          'text': 'the pinned PM agent pm-uid is offline. First, resume it (it keeps '
                                                  "the PM's context): close the other PM pane, then run `projmux "
                                                  'agent resume uid:pm-uid`; resume only after the other PM pane is '
                                                  'closed (two agents on one Claude session were observed on '
                                                  '2026-11-21), never while a live agent already runs that session. '
                                                  'Second, only if it cannot be resumed, re-pin to this agent (uid '
                                                  'pm2-uid): 1. type `re-pin pm2-uid` in this pane; 2. right after '
                                                  'it, with no other prompt in between, ask the PM to run mesh_init '
                                                  'apply; 3. type the popup code'},
                                         {'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': False, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'unknown', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'},
     'work_new': {'events': ['{"agent_uid": "pm2-uid", "at": "2026-11-18T00:00:00Z", "id": "ev-000001", "seq": 1, '
                             '"text": "re-pin pm2-uid", "type": "operator"}'],
                  'pm_repin': ['ev-000001', 'pm2-uid'],
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "this pane is not the pinned PM '
                               "(D109). the pinned PM agent is offline. First, resume it (it keeps the PM's "
                               'context): close the other PM pane, then run `projmux agent resume uid:<pinned uid>`; '
                               'resume only after the other PM pane is closed (two agents on one Claude session were '
                               'observed on 2026-11-21), never while a live agent already runs that session. Second, '
                               'only if it cannot be resumed, re-pin to this agent: 1. type `re-pin <your agent '
                               'uid>` in this pane; 2. right after it, with no other prompt in between, ask the PM '
                               'to run mesh_init apply; 3. type the popup code; your agent uid is in mesh_status '
                               'next: no verbs (rule: not_pinned_pm)", "item_id": null, "row_id": null, "rule": '
                               '"not_pinned_pm", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'this pane is not the pinned PM (D109). the pinned PM agent is '
                                                  "offline. First, resume it (it keeps the PM's context): close the "
                                                  'other PM pane, then run `projmux agent resume uid:<pinned uid>`; '
                                                  'resume only after the other PM pane is closed (two agents on one '
                                                  'Claude session were observed on 2026-11-21), never while a live '
                                                  'agent already runs that session. Second, only if it cannot be '
                                                  'resumed, re-pin to this agent: 1. type `re-pin <your agent uid>` '
                                                  'in this pane; 2. right after it, with no other prompt in between, '
                                                  'ask the PM to run mesh_init apply; 3. type the popup code; your '
                                                  'agent uid is in mesh_status next: no verbs (rule: not_pinned_pm)',
                                       'reason': 'unknown_caller',
                                       'rule': 'not_pinned_pm'},
                             'ok': False},
                  'state_sha256': 'a1b92eba820c0ed9361752bbf33f13f2859ad3b853325c74212b47c44a60cbd9'}}
)
CAPTURES['projmux_unavailable'] = (
    {'hook': {'events': [],
              'pm_repin': None,
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_init': {'events': [],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                                '"unknown", "code": "caller_not_pm", "detail": "mesh_init is a PM tool; label the PM '
                                'pane (D82): start it with `projmux create claude --project <name> --label role=pm`; '
                                'until then every pm tool is refused and the operator-event hook records nothing '
                                '(rule: projmux_unavailable)", "item_id": null, "row_id": null, "rule": '
                                '"projmux_unavailable", "subject": "mesh_init"}'],
                   'result': {'apply': {'error': {'code': 'refused',
                                                  'message': 'mesh_init is a PM tool; label the PM pane (D82): start '
                                                             'it with `projmux create claude --project <name> '
                                                             '--label role=pm`; until then every pm tool is refused '
                                                             'and the operator-event hook records nothing (rule: '
                                                             'projmux_unavailable)',
                                                  'reason': 'caller_not_pm',
                                                  'rule': 'projmux_unavailable'},
                                        'ok': False},
                              'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': [],
                     'pm_repin': None,
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'unknown', 'role': None},
                                'next': [{'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': None, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'unknown', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'work_new': {'events': [],
                  'pm_repin': None,
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': ['{"actor": null, "actor_uid": null, "at": "2026-11-18T00:00:00Z", "caller_kind": '
                               '"unknown", "code": "unknown_caller", "detail": "the caller has no role label (D82): '
                               'no verbs (rule: projmux_unavailable)", "item_id": null, "row_id": null, "rule": '
                               '"projmux_unavailable", "subject": "new"}'],
                  'result': {'error': {'code': 'refused',
                                       'message': 'the caller has no role label (D82): no verbs (rule: '
                                                  'projmux_unavailable)',
                                       'reason': 'unknown_caller',
                                       'rule': 'projmux_unavailable'},
                             'ok': False},
                  'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'}}
)
CAPTURES['projmux_session_unavailable'] = (
    {'hook': {'events': ['{"at": "2026-11-18T00:00:00Z", "error": "projmux_unavailable", "type": "hook_error"}'],
              'pm_repin': None,
              'pm_uid': 'pm-uid',
              'popups': 0,
              'refusals': [],
              'result': {'exit': 0, 'stdout': ''},
              'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_init': {'events': [],
                   'pm_repin': None,
                   'pm_uid': 'pm-uid',
                   'popups': 0,
                   'refusals': [],
                   'result': {'apply': {'applied': True, 'ok': True}, 'dry_ok': True},
                   'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'mesh_status': {'events': [],
                     'pm_repin': None,
                     'pm_uid': 'pm-uid',
                     'popups': 0,
                     'refusals': [],
                     'result': {'identity': {'kind': 'pm', 'role': None},
                                'next': [{'command': None,
                                          'id': 'onboarding.reference',
                                          'operator_only': False,
                                          'text': 'ask the operator to put background docs in docs/reference/ (any '
                                                  'file besides README.md), then say `done`'}],
                                'pm': {'running': True, 'uid': 'pm-uid'},
                                'pm_session': {'context': 'unknown', 'since_event': None, 'unused_events': 0}},
                     'state_sha256': '2964947baedcb3c0867618464baef7496816e8a50f863a4620925ae847104ce0'},
     'work_new': {'events': [],
                  'pm_repin': None,
                  'pm_uid': 'pm-uid',
                  'popups': 0,
                  'refusals': [],
                  'result': {'ok': True},
                  'state_sha256': 'bb248f291298a219d1484f7e7dfade98549a45cb4d0b6cb5b1d0a4c6c80531d9'}}
)


class PinCaptureTests(unittest.TestCase):
    """Each (case, path) answers and writes exactly what it did at the base commit."""

    maxDiff = None

    def check(self, case: str):
        for path in PATHS:
            with self.subTest(path=path):
                self.assertEqual(capture(case, path), CAPTURES[case][path])


for _case in CASES:
    setattr(PinCaptureTests, f"test_{_case}", lambda self, c=_case: self.check(c))
for _case in ("repin_self", "repin_code_refused"):  # WO-0053: their mesh_init path shows the confirm popup
    slow("the fake tmux popup runs the real mesh/confirm.py helper process")(getattr(PinCaptureTests, f"test_{_case}"))


# ---------------------------------------------------------------- the interface of mesh/pin.py
class StubRefusalError(Exception):
    pass


class PinInterfaceTests(unittest.TestCase):
    """`pin.verdict` (may this caller act as the PM; if not, the fixed rule and the existing text) and the handover
    transition (`record_repin`, `check_handover`, `apply`), with stub effects."""

    def setUp(self):
        from mesh import pin  # WO-0056: absent at the base commit

        self.pin = pin
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / ".mesh")
        self.store.create()
        self.calls = []

    def tearDown(self):
        self._tmp.cleanup()

    def set_doc(self, **changes):
        with self.store.locked() as txn:
            txn.commit(replace(txn.doc, **changes))

    @staticmethod
    def agent(uid, phase):
        from mesh.projmux import Agent

        return Agent(uid, uid, "pm", "/", phase, None)

    def test_the_verdict_names_the_rule_and_keeps_the_text(self):
        pin = self.pin
        self.assertEqual(pin.verdict(self.store, "pm-uid", 2), pin.NotPm("pm_ambiguous", pin.PM_AMBIGUOUS_WHY))
        self.assertEqual(pin.verdict(self.store, "pm-uid", 1), pin.NotPm("pm_not_pinned", pin.NOT_PINNED_WHY))
        self.set_doc(pm_uid="pm-uid")
        self.assertIsNone(pin.verdict(self.store, "pm-uid", 1))
        self.assertEqual(pin.verdict(self.store, "pm2-uid", 1), pin.NotPm("not_pinned_pm", pin.OTHER_PM_WHY))
        offline = pin.verdict(self.store, "pm2-uid", 1, agents=(self.agent("pm-uid", "Stopped"),))
        self.assertEqual(offline, pin.NotPm("not_pinned_pm", pin.OFFLINE_PM_WHY))
        self.assertIsNone(pin.verdict(self.store, "pm2-uid", 1, unpinned_ok=True))
        self.assertTrue(pin.OTHER_PM_WHY.startswith("this pane is not the pinned PM (D109). To move the pin: "))
        self.assertIn("the pinned PM agent is offline", pin.OFFLINE_PM_WHY)

    def test_no_state_yet_is_no_verdict(self):
        self.assertIsNone(self.pin.verdict(Store(Path(self._tmp.name) / "none"), "pm-uid", 1))

    def test_the_pin_facts(self):
        pin = self.pin
        self.assertEqual(pin.pinned(None), None)
        self.set_doc(pm_uid="pm-uid")
        doc = self.store.read().doc
        self.assertEqual(pin.pinned(doc), "pm-uid")
        self.assertEqual(pin.facts(doc, None), ("pm-uid", None))
        self.assertEqual(pin.facts(doc, (self.agent("pm-uid", "Running"),)), ("pm-uid", True))
        self.assertEqual(pin.facts(doc, (self.agent("pm-uid", "Stopped"),)), ("pm-uid", False))
        self.assertIsNone(pin.offline_uid(doc, (self.agent("pm-uid", "Running"),)))
        self.assertIsNone(pin.offline_uid(doc, ()))  # absent from the answer: not offline (A9)
        self.assertEqual(pin.offline_uid(doc, (self.agent("pm-uid", "Stopped"),)), "pm-uid")

    def test_the_hook_decision(self):
        pin = self.pin
        doc = self.store.read().doc
        self.assertEqual(pin.hook_decision(doc, "pm-uid", "hello"), ("pm_not_pinned", "event"))
        doc = replace(doc, pm_uid="pm-uid")
        self.assertEqual(pin.hook_decision(doc, "pm-uid", "hello"), (None, "event"))
        self.assertEqual(pin.hook_decision(doc, "pm2-uid", "hello"), ("not_pinned_pm", "event"))
        self.assertEqual(pin.hook_decision(doc, "pm2-uid", "re-pin pm2-uid"), (None, "re_pin"))
        self.assertEqual(pin.hook_decision(doc, "pm2-uid", "re-pin pm3-uid"), ("re_pin_not_self", "re_pin"))
        self.assertEqual(pin.hook_decision(doc, "pm-uid", "re-pin pm-uid"), (None, "event"))  # already pinned
        moved = pin.record_repin(doc, "ev-000007", "pm2-uid")
        self.assertEqual((pin.pinned(moved), pin.pending(moved, "pm2-uid").event_id), ("pm-uid", "ev-000007"))
        self.assertIsNone(pin.pending(moved, "pm3-uid"))

    # -- check_handover: the order of the D109/D114 rules, with every effect a stub
    def check(self, caller_uid, agents=()):
        def refuse(code, detail, rule=None):
            self.calls.append(("refuse", code.value, rule))
            raise StubRefusalError(detail)

        def listed():
            self.calls.append(("agents",))
            if isinstance(agents, Exception):
                raise agents
            return agents

        return self.pin.check_handover(
            self.store,
            caller_uid,
            refuse=refuse,
            prove=lambda rp: self.calls.append(("prove", rp.event_id)),
            agents=listed,
            confirm=lambda: self.calls.append(("confirm",)),
        )

    def test_no_pin_or_the_pinned_caller_needs_no_handover(self):
        self.assertIsNone(self.check("pm-uid"))
        self.set_doc(pm_uid="pm-uid")
        self.assertIsNone(self.check("pm-uid"))
        self.assertEqual(self.calls, [])

    def test_another_caller_without_a_pending_re_pin_is_refused(self):
        self.set_doc(pm_uid="pm-uid")
        with self.assertRaises(StubRefusalError) as cm:
            self.check("pm2-uid")
        self.assertEqual(self.calls, [("refuse", "caller_not_pm", "not_pinned_pm")])
        self.assertEqual(str(cm.exception), f"mesh_init apply: {self.pin.OTHER_PM_WHY} (rule: not_pinned_pm)")

    def test_a_pending_re_pin_is_proven_checked_against_a_running_pin_and_confirmed(self):
        from mesh.model import RePin
        from mesh.projmux import ProjmuxUnavailable

        self.set_doc(pm_uid="pm-uid", pm_repin=RePin("ev-000001", "pm2-uid"))
        rp = self.check("pm2-uid", (self.agent("pm-uid", "Stopped"),))
        self.assertEqual(rp, RePin("ev-000001", "pm2-uid"))
        self.assertEqual(self.calls, [("prove", "ev-000001"), ("agents",), ("confirm",)])
        for agents in ((self.agent("pm-uid", "Running"),), ProjmuxUnavailable("down")):  # Running / fail closed
            self.calls = []
            with self.assertRaises(StubRefusalError):
                self.check("pm2-uid", agents)
            self.assertEqual(self.calls, [("prove", "ev-000001"), ("agents",), ("refuse", "re_pin_refused", None)])

    def test_apply_pins_first_and_otherwise_keeps_the_pin(self):
        pin = self.pin
        doc = self.store.read().doc
        self.assertEqual(pin.pinned(pin.apply(self.store, doc, "pm-uid", None)), "pm-uid")
        self.assertIsNone(pin.apply(self.store, replace(doc, pm_uid="pm-uid"), "pm2-uid", None))


if __name__ == "__main__":
    unittest.main()
