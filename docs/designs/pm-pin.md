# PM pin module and handover (0.3.0 draft)

> Status: operator decision 2026-11-28 after an architecture review of the pin path (report kept outside the repo): candidate 1 first, candidate 2 compared with alternatives in an arena before any order.

## Facts
- The pin is the projmux agent uid (D109), not a pane id. `projmux agent resume uid:<pinned>` keeps the uid, so no re-pin is needed; WO-0045 makes the refusal and `next[0]` say resume first (A9).
- A re-pin is needed only when a NEW PM agent was created. Today the operator does four steps: find the new uid, type `re-pin <uid>` in the new PM pane (D110 human prompt), have the PM run `mesh_init apply`, type the D113 popup code. The pinned agent must not be Running (D114).
- Before WO-0056 the pin rules lived in five places (`mesh/cli.py` `hook_decision`, `mesh/tools.py` `_pin_check` / `_pin`, `mesh/layers.py` `pm_gate`, `mesh/model.py` `RePin`, `mesh/view.py`). Since WO-0056 they live in `mesh/pin.py` (verdict, hook decision, handover check and apply, facts); the re-pin event proof stays a callback from `mesh/tools.py`.

## Candidate 1 - one PM pin module (decided; built as WO-0056)
- New module `mesh/pin.py` owns the pin state and every handover rule (D109, D114, D117, D120). Its interface is two things: a verdict (may this caller act as the PM, and if not, which rule) and the handover transition. The hook, `mesh_init`, `proven_caller` and the view call it.
- A pure move: byte-identical refusals, hook_error codes and `mesh_status` output; existing tests unchanged; one new table test over the pin cases (no pin, same uid, other uid Running, other uid offline, two live PMs, pending re-pin, re-pin naming another uid).
- Order after WO-0045 (same files: `mesh/tools.py`, `mesh/identity.py`, `mesh/view.py`).

## Candidate 2 - handover with one popup (arena 2026-11-28, synthesized; operator decision 2026-11-28: adopted, DEC-0019)
- Arena: two runners and a cross-judge. The judge sided with the base below on the disputed point, checked against the code.
- Finding that decides it: the D110 `re-pin <uid>` prompt stops no same-user lead. Keys a lead sends with `tmux send-keys` into the new PM pane pass the hook's ancestry check (`mesh/cli.py:188`), `live_pms` (`:191`), the D118 session check (`:197`) and the D123 human-origin proof. The only barrier a lead cannot pass alone is the operator typing the D113 code. The prompt step also adds a silent loss mode (hook timeout 10 s, projmux calls up to 15 s) and the D123 ordering trap (any later prompt makes `mesh_init apply` fail closed).
- Finding on the popup: its text is generic (`mesh/confirm.py:108-110`) and it opens on the first client of the pane's session (`mesh/tmux.py:224-230`), not necessarily the client showing that pane.
- Proposed design:
  1. Trigger only inside `mesh_init apply` (already `unpinned_ok` in `pm_gate`, `mesh/layers.py:536`), only when the pinned agent is not Running, exactly one live `role=pm` agent exists and the caller is it. No re-pin prompt, no uid typing. Other PM verbs keep refusing, with the hint "run mesh_init apply".
  2. D3: the handover popup opens only on a client whose current pane is the requesting pane, and names what it confirms: "hand the PM role to <new uid> (pane <pane>); pinned PM <old uid> is <phase>".
  3. Cooldown per project, not per uid (a lead can mint new uids): after an unconfirmed handover popup, no handover popup for 10 minutes, kept in state.json.
  4. Operator steps: new agent 1 (the code); resume 0.
- Stopgap now (B): the not-pinned refusal and `next` print the caller's own uid and the exact steps. Folded into WO-0045 slice 6.
- Changes D109, D114, D117(1), D120 (the human re-pin prompt is no longer required) and D113 (subject line, viewing client). DEC-0017 is unaffected: the pin gives no push authority.
- Live checks before the order: tmux can tell the client currently showing a pane; the popup lands there.

## Rejected
- Automatic re-pin with no human proof: a lead (same user, projmux access) could create a `role=pm` agent, stop the PM and take the operator-approval authority.
- Another identifier (Claude session lineage, the `role=pm` label, the operator's tmux client): each is readable, forgeable or shared by the same user; two agents on one session were observed (2026-11-21).
