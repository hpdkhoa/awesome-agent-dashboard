# SPEC: what this dashboard is

Plan 744e27b6, step s2. Read from the code at commit 5de7ed3 on 2026-12-07.
`python bridge/scripts/check_spec.py` checks sections 2 and 3 against the code.

## 1. Definition

The owner's pick, 2026-12-07, "Control room":

> One owner's control room over their own Claude Code: every idea becomes a plan, every step ends with a receipt, every decision keeps the owner's words.

## 2. State machines

How to read the Code column: file, then function ("-" for no function), then the exact text found there.
The check script fails when one of the three is missing.
"any" in From means the code takes the move from every state. "start" means the record is new.

### 2.1 Step

List in code: `bridge/agent_bridge/inbox.py` · `-` · `STEP_STATES = (` and `bridge/agent_bridge/stepcheck.py` · `-` · `CHECKING = "checking"`

| State | Means | Code |
|---|---|---|
| next | The step waits for a run. A step with no report shows next. | `bridge/agent_bridge/inbox.py` · `-` · `STEP_STATES = ("next", "now", "done", "failed")` |
| now | A session works on the step. | `bridge/agent_bridge/inbox.py` · `step_update` · `if state == "now" and late:` |
| checking | The session reported done. The step waits for its receipt. | `bridge/agent_bridge/stepcheck.py` · `-` · `CHECKING = "checking"` |
| done | The step has its receipt. | `bridge/agent_bridge/stepcheck.py` · `settle` · `state = "done" if receipt else "failed"` |
| failed | The session reported failed, or the receipt check failed. | `bridge/agent_bridge/stepcheck.py` · `settle` · `state = "done" if receipt else "failed"` |

| From | To | Who or what moves it | Code |
|---|---|---|---|
| any | next | The session reports next. | `bridge/agent_bridge/inbox.py` · `step_update` · `saved = CHECKING if state == "done" else state` |
| any | now | The session reports now. Refused while an earlier step's revise is due. | `bridge/agent_bridge/inbox.py` · `step_update` · `if state == "now" and late:` |
| any | failed | The session reports failed. | `bridge/agent_bridge/inbox.py` · `step_update` · `saved = CHECKING if state == "done" else state` |
| any | checking | The session reports done. The bridge saves checking, never done. | `bridge/agent_bridge/inbox.py` · `step_update` · `saved = CHECKING if state == "done" else state` |
| checking | done | The ticked check exits 0, or the picture check passes. | `bridge/agent_bridge/stepcheck.py` · `settle` · `if results.read(store, pid, sid, rid).get("state") != CHECKING:` |
| checking | failed | The ticked check fails, or the picture check says fail. | `bridge/agent_bridge/stepcheck.py` · `settle` · `state = "done" if receipt else "failed"` |
| checking, failed | done | The owner gives the receipt on the page. Only for a step that was reported done. | `bridge/agent_bridge/stepcheck.py` · `owner_confirm` · `if step.get("state") not in (CHECKING, "failed") or not reported:` |
| failed | checking | The owner ticks the check in the inbox. The check runs again. | `bridge/agent_bridge/stepgate.py` · `act` · `results.save(store, pid, sid, rid, {"state": CHECKING,` |
| done | failed | The owner presses Run check on a done step and the check fails. | `bridge/agent_bridge/stepcheck.py` · `_run` · `elif not ok and step.get("state") == "done":` |
| now | next | The owner stops the run before it reports. | `bridge/agent_bridge/runs.py` · `_step_back` · `stopped = {"state": "next", "by": "stop"` |
| any | next | The owner goes back to an earlier result. The step's results stay. | `bridge/agent_bridge/results.py` · `clear` · `"state": "next", "resultId": None` |

### 2.2 Phase

List in code: `bridge/agent_bridge/inbox.py` · `-` · `PHASES = (`

| State | Means | Code |
|---|---|---|
| explore | Questions and the harness. No step runs. | `bridge/agent_bridge/inbox.py` · `-` · `PHASES = ("explore", "build", "verify", "remove", "optimize", "done")` |
| build | Steps run. | `bridge/agent_bridge/inbox.py` · `-` · `PHASES = ("explore", "build", "verify", "remove", "optimize", "done")` |
| verify | The built work is checked. | `bridge/agent_bridge/inbox.py` · `-` · `PHASES = ("explore", "build", "verify", "remove", "optimize", "done")` |
| remove | Dead parts are taken out. | `bridge/agent_bridge/inbox.py` · `-` · `PHASES = ("explore", "build", "verify", "remove", "optimize", "done")` |
| optimize | The work is made better. | `bridge/agent_bridge/inbox.py` · `-` · `PHASES = ("explore", "build", "verify", "remove", "optimize", "done")` |
| done | The plan's work is over. | `bridge/agent_bridge/inbox.py` · `-` · `PHASES = ("explore", "build", "verify", "remove", "optimize", "done")` |

| From | To | Who or what moves it | Code |
|---|---|---|---|
| start | explore | A new plan opens. | `bridge/agent_bridge/inbox.py` · `plan_start` · `"phase": PHASES[0]` |
| start | explore | The owner forks a plan from a result. | `bridge/agent_bridge/forks.py` · `open` · `"phase": PHASES[0]` |
| any | any | The owner presses a phase button. The bridge records it with no Claude run. | `bridge/agent_bridge/runs.py` · `_phase` · `phase=str(c.get("phase") or ""), order=str(c.get("ownerText") or "")` |
| any | any | The owner orders the move in a message. The session records it with the owner's words. | `bridge/agent_bridge/inbox.py` · `plan_version` · `if phase != was and not order:` |

The code has no fixed order of phases: the owner moves forward or back to any phase.

### 2.3 Run status

List in code: `web/src/data.ts` · `-` · `"lost" | "cancelled"`

| State | Means | Code |
|---|---|---|
| new | The run is asked for. The bridge has not taken it. | `bridge/agent_bridge/runs.py` · `step` · `if c.get("status") == "new":` |
| waiting | The bridge holds the run for a reason it names. | `bridge/agent_bridge/runs.py` · `_message` · `"status": "waiting", "waitReason": "round"` |
| running | A process works on it. | `bridge/agent_bridge/runs.py` · `_start` · `"status": "running"` |
| stopping | The owner pressed Stop. The process is ending. | `bridge/agent_bridge/runs.py` · `_stop` · `{"status": "stopping"}` |
| stopped | The run ended by the owner's Stop. | `bridge/agent_bridge/runs.py` · `_end_stopped` · `{"status": "stopped", "endedAt": now_iso()}` |
| done | The run ended well. | `bridge/agent_bridge/runs.py` · `_finish` · `fields["status"] = "done"` |
| failed | The run ended with an error, or the bridge refused it. | `bridge/agent_bridge/runs.py` · `_finish` · `fields["status"] = "failed"` |
| lost | The bridge restarted and the run's process was gone. | `bridge/agent_bridge/runs.py` · `forget_lost` · `{"status": "lost", "endedAt": now_iso(), "error": error}` |
| paused | The usage limit or the round budget held the run. | `bridge/agent_bridge/runs.py` · `_pause` · `fields = {"status": "paused"` |
| cancelled | The owner cancelled a message before it ran. | `web/src/data.ts` · `-` · `status: "cancelled", endedAt: new Date().toISOString()` |

| From | To | Who or what moves it | Code |
|---|---|---|---|
| start | new | The page or the bridge asks for a run. | `web/src/data.ts` · `-` · `id, action: "message", machine, sessionId, cwd, prompt, status: "new"` |
| new | running | The bridge starts the process. | `bridge/agent_bridge/runs.py` · `_start` · `"status": "running"` |
| new | waiting | The session is busy, a round is open, a copy is being made or resources are low. | `bridge/agent_bridge/runs.py` · `_message` · `"status": "waiting", "waitReason": why` |
| waiting | running | The reason is gone. The bridge starts the process. | `bridge/agent_bridge/runs.py` · `_message` · `{"status": "running", "workType": wt, "pid": p.pid` |
| new | failed | The bridge refuses the run and says why. | `bridge/agent_bridge/runs.py` · `_message` · `{"status": "failed", "error": "A message needs a session and some text."}` |
| new, waiting | cancelled | The owner cancels the message on the page. | `web/src/data.ts` · `-` · `status: "cancelled", endedAt: new Date().toISOString()` |
| running | done | The process ends with a result. | `bridge/agent_bridge/runs.py` · `_finish` · `fields["status"] = "done"` |
| running | failed | The process ends with an error. | `bridge/agent_bridge/runs.py` · `_finish` · `fields["status"] = "failed"` |
| running | paused | The usage limit or the round budget is reached. | `bridge/agent_bridge/runs.py` · `_finish` · `"status": "paused", "roundPaused": True` |
| paused | done | The owner continues it. The leftover work goes on as a new run. | `bridge/agent_bridge/runs.py` · `_continue` · `{"status": "done" if nid else "failed", "endedAt": now_iso(),` |
| paused | failed | The continue is refused. | `bridge/agent_bridge/runs.py` · `_continue` · `{"status": "done" if nid else "failed", "endedAt": now_iso(),` |
| running | stopping | The owner presses Stop. | `bridge/agent_bridge/runs.py` · `_stop` · `{"status": "stopping"}` |
| stopping | stopped | The process is gone. | `bridge/agent_bridge/runs.py` · `_finish` · `fields["status"] = "stopped"` |
| running | lost | The bridge restarts and finds no live process for the run. | `bridge/agent_bridge/runs.py` · `forget_lost` · `{"status": "lost", "endedAt": now_iso(), "error": error}` |

A run whose process still lives after a bridge restart stays running: the bridge follows it again (`forget_lost`).

### 2.4 Inbox item

List in code: `web/src/data.ts` · `-` · `"delivering" |`

| State | Means | Code |
|---|---|---|
| open | The item waits for the owner. | `bridge/agent_bridge/inbox.py` · `post` · `"status": "open"` |
| answered | The owner answered. The session does not have the answer yet. | `web/src/data.ts` · `-` · `{ status: "answered", answer: { choice, text, at: new Date().toISOString() }, error: null }` |
| delivering | The bridge sends the answer to the session as a run. | `bridge/agent_bridge/deliver.py` · `deliver` · `{"status": "delivering", "commandId": cid, "lastTryAt": now_iso()}` |
| delivered | The session has the answer. | `bridge/agent_bridge/inbox.py` · `take_answer` · `{"status": "delivered", "deliveredAt": now_iso(), "deliveredVia": "live"}` |
| closed | The item is over with no delivery: withdrawn, cancelled, reviewed or stopped. | `bridge/agent_bridge/inbox.py` · `withdraw` · `{"status": "closed", "waitReason": None,` |

| From | To | Who or what moves it | Code |
|---|---|---|---|
| start | open | A session asks, suggests or posts a result. | `bridge/agent_bridge/inbox.py` · `post` · `"status": "open"` |
| open | answered | The owner answers on the page. | `web/src/data.ts` · `-` · `{ status: "answered", answer: { choice, text, at: new Date().toISOString() }, error: null }` |
| answered | delivered | The waiting session takes the answer itself. | `bridge/agent_bridge/inbox.py` · `take_answer` · `{"status": "delivered", "deliveredAt": now_iso(), "deliveredVia": "live"}` |
| answered | delivering | The session no longer waits. The bridge starts a run that carries the answer. | `bridge/agent_bridge/deliver.py` · `deliver` · `{"status": "delivering", "commandId": cid, "lastTryAt": now_iso()}` |
| delivering | delivered | The run that carried the answer ends well. | `bridge/agent_bridge/runs.py` · `_finish` · `{"status": "delivered", "deliveredAt": now_iso(), "deliveredVia": "resume", "error": None}` |
| delivering | answered | The run fails. The answer waits for the next try. | `bridge/agent_bridge/runs.py` · `_message` · `self._answer_back(c, {"status": "answered", "error": said})` |
| delivering | closed | The owner stops the run before it reaches the session. | `bridge/agent_bridge/runs.py` · `_finish` · `{"status": "closed", "error": "Stopped on the page before it reached the session."}` |
| open | closed | The session withdraws the item. | `bridge/agent_bridge/inbox.py` · `withdraw` · `{"status": "closed", "waitReason": None,` |
| open | closed | The owner reviews a result with no note, or cancels its review. | `bridge/agent_bridge/inbox.py` · `settle_review` · `{"status": "closed", "verdict": v, "deliveredAt": now_iso(),` |
| answered | closed | The bridge handles the answer itself (a step gate answer). | `bridge/agent_bridge/stepgate.py` · `act` · `done = {"status": "closed", "gateDone": {"choice": pick, "at": now_iso()}` |
| answered | open | The owner wrote words with no button on a step gate. The words go to the session and the question waits again. | `bridge/agent_bridge/stepgate.py` · `act` · `{"status": "open", "answer": None,` |
| delivered, closed | answered | The owner reopens an answer on the page. | `web/src/data.ts` · `-` · `status: "answered", reopened: true, error: null,` |

## 3. Walls

A wall is never scored, traded or skipped. Each wall names the code that holds it and a test that exists.
"Not held yet" says where the code or the tests fall short today. Step s3 tests these in any order of calls.

| No | Wall | Guard in code | Test | Not held yet |
|---|---|---|---|---|
| W1 | No step runs in Explore. | `bridge/agent_bridge/chain.py` · `_one` · `return self._stop(ch, "the plan is in Explore: no step runs there")` and `bridge/agent_bridge/moves.py` · `act` · `raise ValueError("the plan is in Explore: no step runs there")` | `bridge/tests/test_chain.py::test_explore_and_other_machines` and `bridge/tests/test_moves.py::test_no_move_while_run_all_goes_and_no_run_in_explore` | The step report call itself has no phase check: a session can report now or done on a step in Explore. A single step run sent as a message has no phase check in the bridge. |
| W2 | Only the owner moves a phase. | `bridge/agent_bridge/inbox.py` · `plan_version` · `raise ValueError("Only the owner moves a phase. Move it when the owner orders it, and give the owner's "` | `bridge/tests/test_phases.py::test_a_phase_moves_only_on_the_owners_order_as_a_plain_version` and `bridge/tests/test_phases.py::test_the_phase_button_moves_the_phase_in_the_bridge_with_no_claude_run` | The guard asks for words in "order". It cannot tell the owner's words from words a session writes there itself. |
| W3 | Done needs a receipt. | `bridge/agent_bridge/inbox.py` · `step_update` · `saved = CHECKING if state == "done" else state` and `bridge/agent_bridge/stepcheck.py` · `owner_confirm` · `if step.get("state") not in (CHECKING, "failed") or not reported:` | `bridge/tests/test_receipt.py::test_done_with_neither_a_ticked_check_nor_a_picture_waits_and_asks_the_owner` and `bridge/tests/test_receipt.py::test_done_with_a_ticked_check_that_fails_turns_failed_and_stops_the_chain` and `bridge/tests/test_receipt.py::test_owner_receipt_turns_a_reported_step_done_and_refuses_one_never_reported` | Nothing found. |
| W4 | A plan version never loses a part. | `bridge/agent_bridge/inbox.py` · `refuse_loss` · `raise ValueError("Plan-loss gate: this version drops "` | `bridge/tests/test_inbox.py::test_plan_loss_gate_keeps_the_data_and_refuses_a_drop` | The gate counts rules, lessons and leftover lines. A version that swaps one line for another with the same count passes. Words in "order" switch the gate off. |
| W5 | No Claude token is stored (terms wall T5). | `bridge/agent_bridge/usage.py` · `claude_usage` · `token = o.get("accessToken")` and `bridge/agent_bridge/files.py` · `-` · `SECRET_NAMES = (".env", "id_rsa", "id_ed25519", "credentials", ".npmrc", ".netrc", ".pypirc")` | `bridge/tests/test_bridge.py::test_secrets_never_leave_the_machine` and `bridge/tests/test_usage.py::test_usage_call_needs_the_owner` | The usage check reads the token from the sign-in file on the PC and sends it to Anthropic's usage address only. dashboard/PLAN.md T5 says "never read, copy or store". No test asserts that the token is written nowhere. |
| W6 | Nobody else's work runs on the owner's PC (terms wall T4). | `bridge/agent_bridge/playcalls.py` · `-` · `Rule T4 (no one else's work on the owner's plan)` | `bridge/tests/test_playcalls.py::test_other_player_refused_100_percent` and `tests/rules.test.ts::refused` | The page rules test needs the Firestore emulator; CI runs it, the bridge suite does not. |

## 4. Spec lines

One line per product feature of the plan board. The owner approves each line before its feature is built (the owner's pick "3 gates", gate 2).
Approval column: "waits" until the owner approves this file on the page.

| No | Feature | Must do | Steps | Approval |
|---|---|---|---|---|
| F1 | Both halves checked on every push | Every push runs the page tests and the bridge tests on GitHub. A failing wall test turns the push red. | s1 | waits |
| F2 | Written definition and spec | This file holds the definition, the state tables, the walls and the spec lines. The check script passes on every push. README and dashboard/PLAN.md carry the same definition sentence. | s2, s11 | waits |
| F3 | Walls tested in any order | For each wall of section 3, a test fires bridge calls in a random order on a temp store and checks the wall after each call. With the guard removed, the test fails and prints the shortest failing order. | s3 | waits |
| F4 | Restart and delivery model (optional) | A small model covers a bridge restart in the middle of a run and an answer delivered exactly once. The checker ends with no wall broken on the stated bounds. Each finding has a bridge test. | s4 | waits |
| F5 | Test strength number (optional) | A mutation run on inbox.py and chain.py gives the share of seeded changes the tests catch. Each survivor on a wall gets a test or a written reason. | s5 | waits |
| F6 | Idea ledger | The bridge holds the rounds of an idea as fixed slots: goal, done means, limits, out of scope, edge cases, walls. A slot is open, answered or assumed. A round asks open slots only, in one batch. Each answer closes its slot and becomes a KB decision. The same idea gives the same slots in the same order. The Build move is refused with an open slot or a spec line not approved. The plan page shows each slot, the count per round and an owner-only Waive tick. | s6, s7 | waits |
| F7 | Edge-case slots | Every idea gets the fixed 8 of section 4.1 in the same order, each with Keep or Drop. The agent adds at most 4 more, marked as the agent's; a fifth is refused. Each kept case is quoted in the check of the step that handles it. A dropped case appears in none. | s8 | waits |
| F8 | Production standard | A feature is ready only with all five: CI green on page and bridge, a receipt picture with markers, its spec line here, a random-order test on each wall it touches, an undo note. The bridge names what is missing. | s9 | waits |
| F9 | Product approval | A Products tab lists every waiting feature of every plan with its five checks. The plan board's feature row shows the same record. Approve works in either place and writes one record with the date and the owner's words. A phone push goes out when a feature turns ready. Only the owner approves. | s10 | waits |

### 4.1 The fixed 8 edge cases

The owner's pick, 2026-12-07: "Fixed 8 + up to 4 extra".

1. Phone, 390 px
2. Empty data
3. Failed data
4. Old data
5. Long lists
6. Newest first
7. Restart mid-run
8. Two boxes

Cases 1 to 7 come from the held edge-case round of `planfrom.py`. Case 8 is Claude's addition. The owner confirms or drops it when approving this file.
