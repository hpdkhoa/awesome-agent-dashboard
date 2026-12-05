"""The inbox MCP server: the tools a Claude Code session calls (inbox_ask, plan_version, step_update and the rest).

Split out of inbox.py (2026-12-05). cli.py starts it: `python -m agent_bridge inbox`.
"""
import json
import os
import threading
import time

from .inbox import ARCHIVER_WAIT, BEAT_SECONDS, Inbox, MAX_WAIT_MINUTES, POLL_SECONDS, box_name
from .plandata import NO_BOARD
from .replies import approval_reply
from .reportdata import (
    CANCELLED, clean_result_report, missing_changes, missing_quotes, missing_written, now_iso, parent_note,
    parents_of
)


def server(slog=None):
    """The MCP server each Claude Code session starts (stdio). Registered with `claude mcp add --scope user`.
    slog: the start log (startlog.py); each step writes its line when it is reached."""
    step = slog.step if slog is not None else lambda name: None
    import asyncio

    from mcp.server.mcpserver import Context, MCPServer

    step("mcp-code")
    from .auth import Session
    from .config import Config
    from .firestore import Firestore

    cfg = Config.load()
    from .push import pusher

    from .store import open_store

    step("config")
    store = open_store(cfg)
    step("database")
    push = pusher(store, cfg.owner_email)
    inbox = Inbox(store, box_name(cfg.machine), cfg.roots, os.environ.get("CLAUDE_CODE_SESSION_ID", ""), os.getcwd(), push)

    def beat_forever():
        while True:
            try:
                inbox.beat()
            except BaseException:
                pass
            time.sleep(BEAT_SECONDS)

    threading.Thread(target=beat_forever, daemon=True).start()

    mcp = MCPServer(
        "agent-inbox",
        instructions=(
            "The owner's dashboard inbox. Post a decision the owner must make with inbox_ask (give options and mark "
            "the one you recommend), a result to review with inbox_result, and an idea with inbox_suggest. For planning "
            "with rounds of questions, open a plan with plan_start, post each new version with plan_version. Only the "
            "owner closes or reopens a plan, on the page; closed is a label and never stops work on it. Every question "
            "you ask joins the round of your plan's current version. While a plan is yours, every option of every question carries an example (before and after pictures, a "
            "code diff with a benchmark, or a draft). A plan with parts makes a new version only when its data "
            "changes; report work on a step with step_update, which never makes a plan version. A plan has a phase: "
            "explore, build, verify, remove, optimize, done. Every plan starts in explore, where no step runs. Only the "
            "owner moves the phase, forward or back, with the phase buttons on the page: the bridge records that move "
            "itself as a plain version, never you. Only when the owner orders a move in a message, record it with "
            "plan_version(phase=..., order=the owner's words), a plain version. In explore, list the harness with plan_version(harness=[...]): the tools and "
            "context each step needs and each step's check; the owner approves every item on the page. While a "
            "dashboard run works, keep its headline current with headline (now, next; done/total and ETA for heavy "
            "work): at the start and at least every 5 minutes."
        ),
    )

    async def wait_for(item_id: str, minutes: float, ctx: Context) -> str:
        """Polls for item_id's answer with the session marked as polling (waitingOn) for the whole wait."""
        await asyncio.to_thread(inbox.set_waiting, item_id, True)
        try:
            return await poll_for(item_id, minutes, ctx)
        finally:
            await asyncio.to_thread(inbox.set_waiting, item_id, False)

    async def poll_for(item_id: str, minutes: float, ctx: Context) -> str:
        """Waits for the answer to item_id, or to every question of its batch. Returns early when the owner asks back."""
        minutes = max(1.0, min(minutes, MAX_WAIT_MINUTES))
        end = time.time() + minutes * 60
        step = 0
        first = await asyncio.to_thread(inbox.store.get, f"inbox/{item_id}") or {}
        ids = [item_id]
        if first.get("batchId"):
            ids = [i["id"] for i in sorted(await asyncio.to_thread(inbox.store.where, "inbox", "batchId", first["batchId"]),
                                           key=lambda i: i.get("batchIndex", 0))] or ids
        if first.get("reviewId"):
            # the questions of one review are answered and taken together, once (the owner, 2026-11-28)
            more = await asyncio.to_thread(inbox.store.where, "inbox", "reviewId", first["reviewId"])
            ids += [i["id"] for i in sorted(more, key=lambda i: (i.get("createdAt", ""), i.get("batchIndex", 0)))
                    if i["id"] not in ids and i.get("kind") == "question"]
        while time.time() < end:
            for i in ids:
                ask = await asyncio.to_thread(inbox.ask_back, i)
                if ask:
                    title = next((x.get("title", "") for x in [await asyncio.to_thread(inbox.store.get, f"inbox/{i}") or {}]), "")
                    return (f'The owner asks back on "{title}" (id {i}): "{ask.get("text", "")}". This is not an answer. '
                            f"Reply in a few words with inbox_reply(item_id=\"{i}\", text=...) (draw it with an svg when "
                            f"it can be drawn), or, when the owner wants this question, its options or a drawing "
                            f"changed, change only it in place with inbox_redraw(item_id=\"{i}\", ...) (never a new "
                            f"batch); then call inbox_wait(item_id=\"{item_id}\").")
            items = [await asyncio.to_thread(inbox.store.get, f"inbox/{i}") or {} for i in ids]
            if all(x.get("status") == "answered" or x.get("withdrawn") for x in items) and any(x.get("status") == "answered" for x in items):
                texts = [t for i in ids if (t := await asyncio.to_thread(inbox.take_answer, i))]
                if texts:
                    note = parent_note(parents_of(items))
                    extra = await asyncio.to_thread(inbox.other_replies, item_id)
                    return "\n".join([*texts, *([note] if note else []), *extra])
            if any(x.get("closedWhy") == CANCELLED for x in items):
                return "The owner cancelled the review: its questions are closed, nothing to do."
            if items[0].get("kind") == "result" and items[0].get("verdict"):
                return f"The owner closed review {item_id} as {items[0]['verdict']}: nothing to do."
            step += 1
            try:
                await ctx.report_progress(step, None, "waiting for the owner's answer")
            except Exception:
                pass
            await asyncio.sleep(POLL_SECONDS)
        return (
            f"No answer yet after {minutes:.0f} minutes. The question stays open in the inbox (id {item_id}). "
            "Call inbox_wait with this id to keep waiting, or go on with other work. If this session closes, the "
            "answer will be delivered by resuming it."
        )

    async def wait_coordinator(ids: list[str], minutes: float, ctx: Context) -> str:
        """F7: waits for the plan session's answers to coordinator questions (coordinator.py)."""
        from . import coordinator as co
        minutes = max(1.0, min(minutes, MAX_WAIT_MINUTES))
        end, step, got = time.time() + minutes * 60, 0, {}
        while time.time() < end:
            for i in ids:
                if i not in got and (t := await asyncio.to_thread(co.take, inbox.store, i)):
                    got[i] = t
            if len(got) == len(ids):
                return "\n".join(got[i] for i in ids)
            step += 1
            try:
                await ctx.report_progress(step, None, "waiting for the coordinator (the plan's session)")
            except Exception:
                pass
            await asyncio.sleep(POLL_SECONDS)
        return "\n".join([*got.values(), f"No coordinator answer yet after {minutes:.0f} minutes for "
                          + ", ".join(i for i in ids if i not in got) + ". Call inbox_wait with the id to keep waiting."])

    @mcp.tool()
    async def inbox_ask(question: str, ctx: Context, title: str = "", options: list[dict] | None = None,
                        recommended: int | None = None, context: str = "", wait_minutes: float = MAX_WAIT_MINUTES,
                        more_questions: list[dict] | None = None, route: str = "",
                        files: list[str] | None = None, review: str = "") -> str:
        """Ask the owner on the dashboard and wait for the answer. Draw before you write: the owner reads pictures
        faster than words.

        options: a list of {"label": short choice, "detail": one line, "differs": what is different about this
        option, a few words on the same point for every option, "example": {...}}. Each option needs a drawing
        (example type visual) or a differs line. recommended: the index of the option you recommend. context: the
        facts the owner needs to decide. wait_minutes: up to 25; then call inbox_wait.
        more_questions: other questions asked together, each {"question", "title", "options", "recommended"}: the
        owner sees and answers them as one batch, and you get all the answers at once.
        The owner may ask back before answering: you then get their question; reply with inbox_reply, or change that
        one question in place with inbox_redraw (never a new batch), and wait again.

        example (required on every option while a plan is open), one of:
        {"type": "visual", "svg": an inline <svg> drawing of the option, small, labelled, no script};
        {"type": "image", "before": file path, "after": file path, "note": what to look at} (same view, with markers);
        {"type": "code", "diff": unified diff, "bench": [{"name", "before", "after", "measured": true|false,
         "source": the run that measured it}]} (say measured false for an estimate);
        {"type": "text", "draft": the draft text}.

        route (required, F7: ask the right party): who decides. scope, policy, approval or spend: only the owner
        decides; it goes to the owner's inbox. coordinator: GPU, host, job, CI, review, disk and agent conflicts; the
        plan's own session answers it and it never reaches the owner's inbox. Each of more_questions names its own
        route; one batch goes to one party (owner topics together, or coordinator questions together).
        files: full paths of every file the question is about or changed; each shows as a preview link (its name only)
        on the page, and every file the text names is added too. Each of more_questions may give its own "files".
        review: the id of your result (inbox_result) that these questions belong to: they are listed inside that
        review card under Needs Approval, not as their own inbox message, and all their answers (and the review's own
        note) reach you once, when the last one is answered (the owner, 2026-11-28: "the question will listed inside
        the review/report if it is belong to this review, not like current 2 messages and send two times when I
        answered each"). Ask on a review only for what that result needs; never repeat the question in its report.
        Left out after the owner answered a review: the question joins that review (its parent) by itself; after answers
        on several reviews, name the one. Left out with no parent: it joins the open card this run posted (this turn,
        or the step run's own card; the owner, 2026-12-02), several such cards: name the one. review="none": a
        separate question, its own inbox message.
        """
        from . import coordinator as co
        try:
            party, ids = await asyncio.to_thread(co.ask, inbox, question, title, options, recommended, context,
                                                 more_questions, route, files, review)
        except ValueError as e:
            return f"Not asked: {e}"
        if party == co.COORDINATOR:
            return await wait_coordinator(ids, wait_minutes, ctx)
        item_id = ids[0]
        return await wait_for(item_id, wait_minutes, ctx)

    claims_box: list = []

    def claims():
        """F8: the claims client, made on first use (the control plane: Firestore; this box's copy: the store)."""
        if not claims_box:
            from .claims import Claims
            control = Firestore(Session(cfg))
            from .config import data_dir
            from .identity import load_names

            claims_box.append(Claims(control, store, cfg.machine, former=load_names(data_dir())))
        return claims_box[0]

    inbox.next_run = lambda plan_id, step_id, least: claims().next_run(plan_id, step_id, least)

    @mcp.tool()
    async def claim(step: str = "", folder: str = "", release: bool = False) -> str:
        """Claim your run of a step of your plan, or a folder, for this box before you work on it (F8, rules-review:
        "Claim every gap you work on"). A step's claim is per run: another run of the step may go at the same time, the
        same run never on two boxes. A claim held by another box refuses you with its box, session and time: then do
        not work on it. step: a step id of this session's plan; folder: a full path. release: drop your claim. Your
        claims also go when your run ends."""
        from .claims import folder_key, holder_text, run_key
        from .results import root_run

        def my_run() -> tuple[str, str]:
            c = inbox.running_command() or {}
            ours = c.get("id") and step and c.get("stepId") == step and c.get("planId") == plan["id"]
            return (c["id"], root_run(inbox.store, c["id"])) if ours else ("", "")
        plan = await asyncio.to_thread(inbox.open_plan) if step else None
        if step and not plan:
            return "No plan in this session: claim a folder instead."
        try:
            if release:
                _, root = await asyncio.to_thread(my_run)
                key = run_key(plan["id"], step, root or inbox.session_id) if step else folder_key(folder)
                ok = await asyncio.to_thread(claims().release, key)
                return f"Released {key}." if ok else f"No claim of this box on {key}."
            run_id, root = await asyncio.to_thread(my_run)
            ok, held = await asyncio.to_thread(claims().take, "step" if step else "folder", inbox.session_id, run_id,
                                               "session", plan["id"] if plan else "", step, folder, root)
        except ValueError as e:
            return f"Not claimed: {e}"
        except SystemExit as e:  # Firestore refused: the control plane is down
            return f"Not claimed: the control plane did not answer ({str(e)[:160]})."
        return (f"Claimed {held['key']} for box {held['machine']}." if ok
                else f"Refused: {holder_text(held)}. Do not work on it.")

    @mcp.tool()
    async def live_file(file: str, add: str = "") -> str:
        """Only for a run on another box than the one that has the plan's real folders: adds lines to the end of a live
        file there (the feedback log), or, with add empty, reads it. file: its name or its full path on that box. That
        box's bridge writes it; a run on that box itself uses the file at its real path."""
        from . import livefiles

        try:
            i = await asyncio.to_thread(livefiles.ask, inbox.store, inbox.machine, inbox.cwd, file, add)
        except ValueError as e:
            return str(e)
        for _ in range(45):
            await asyncio.sleep(2)
            if (said := await asyncio.to_thread(livefiles.take, inbox.store, i)) is not None:
                return said
        return await asyncio.to_thread(livefiles.drop, inbox.store, i)

    @mcp.tool()
    async def inbox_reply(item_id: str, text: str) -> str:
        """Reply to the owner's question back on an inbox question: a few words (an svg drawing in the text is fine
        when it explains better). It never answers the question for the owner. Then call inbox_wait."""
        ok = await asyncio.to_thread(inbox.reply, item_id, text)
        return "Replied. Call inbox_wait to wait for the answer." if ok else f"No question {item_id}."

    @mcp.tool()
    async def inbox_redraw(item_id: str, note: str = "", question: str | None = None, options: list[dict] | None = None,
                           option: int | None = None, svg: str | None = None, recommended: int | None = None) -> str:
        """Change one open question in place when the owner asks back for it (a new drawing, a sharper question,
        better options). Only this question changes: the rest of its batch and the owner's saved answers stay; never
        post a new inbox_ask for this. option + svg: swap the drawing of option number option (0 = a). options: the
        whole new option list (same form and checks as inbox_ask). question: the new question text. note: a few words
        on what changed, shown in the thread. The question is marked redrawn, its old form kept. Then call inbox_wait."""
        why = await asyncio.to_thread(inbox.redraw, item_id, note, question, options, option, svg, recommended)
        return why or "Redrawn in place. Call inbox_wait to wait for the answer."

    @mcp.tool()
    async def inbox_wait(item_id: str, ctx: Context, wait_minutes: float = MAX_WAIT_MINUTES) -> str:
        """Keep waiting for the answer to an earlier inbox_ask (the owner's, or the coordinator's)."""
        if await asyncio.to_thread(inbox.store.get, f"coordinator/{item_id}"):
            return await wait_coordinator([item_id], wait_minutes, ctx)
        return await wait_for(item_id, wait_minutes, ctx)

    # Text only: Claude Code refuses a permission answer that also carries structured content ("Expected a single text
    # block param"), which the SDK adds to any tool returning str unless told not to.
    @mcp.tool(structured_output=False)
    async def inbox_approve(tool_name: str, input: dict, tool_use_id: str = "") -> str:
        """Permission prompt for runs started from the dashboard: the owner allows or denies the call in the inbox."""
        import json

        item_id = await asyncio.to_thread(
            inbox.post, "approval", f"Allow {tool_name}?", json.dumps(input, indent=1, ensure_ascii=False)[:3500],
            [{"label": "Allow", "detail": "run this call"}, {"label": "Deny", "detail": "the session is told it was denied"}],
        )
        what = input.get("command") or input.get("description") or input.get("file_path") or json.dumps(input, ensure_ascii=False)
        await asyncio.to_thread(push.notify, f"Approval needed: {tool_name}", str(what)[:160], f"/?item={item_id}", item_id)
        end = time.time() + MAX_WAIT_MINUTES * 60
        while time.time() < end:
            item = await asyncio.to_thread(inbox.store.get, f"inbox/{item_id}")
            if item and item.get("status") == "answered":
                await asyncio.to_thread(inbox.store.update, f"inbox/{item_id}",
                                        {"status": "delivered", "deliveredAt": now_iso(), "deliveredVia": "live"})
                return approval_reply(item, input)
            await asyncio.sleep(POLL_SECONDS)
        await asyncio.to_thread(inbox.store.update, f"inbox/{item_id}", {"status": "closed", "error": "No answer in time; denied."})
        return approval_reply(None, input)

    @mcp.tool()
    async def plan_start(title: str, text: str = "", note: str = "", parts: dict | None = None, source: str = "",
                         harness: list | None = None) -> str:
        """Open a plan on the dashboard, always in the latest format: parts is required (a plan with text only is
        refused). text: an extra markdown note for version 1, if you have one. Questions you ask with inbox_ask
        (or your question box) while the plan is open join it, in the round of its current version.

        parts: the six parts of a plan from a session, in this order: {"goal": markdown (quote the owner), "summary":
        markdown (cite log entries as #n), "rules": [{"rule", "source"}], "lessons": [{"lesson", "taught_by",
        "applied_in"}], "leftover": [text], "steps": [{"id", "title", "does", "check", "needs": the step
        ids that must be done first ([] when it can start any time; left out: every step before it), "new": true for
        work the record does not hold, "optional": true to propose the step optional (the owner ticks it on the page;
        an optional step the owner ticked holds no later step)}],
        "board": {"what_for": one line, what the plan is for, "idea": [short lines, how], "product": [{"feature": the
        final product's feature, short, "steps": [the step ids that build it]}], "materials": [{"name", "path": the
        full path (none for a material the owner gave as text), "kind": "story" (story text), "material" (the
        owner's material, references, logs) or "file" (maps, pictures, tools), "note"}]}}. The board is the plan's
        main look: the page colors each feature from its steps' states. materials: the latest version of each file,
        material and story of the plan, one entry each (the owner's words, 2026-11-17: "only keep the latest version
        of each file/material and stories"); the bridge keeps the newest vN of a family. Send it again with every
        version, updated. Sources (the owner's picks, 2026-11-19: "Source chip per line", "Source field per line"):
        what_for and each idea line may be {"text", "src": [ids]}; an id is a part (goal, summary, rules, lessons,
        leftover, steps), a step id, a KB record (dec:N, rule:N, find:N, att:N, les:N) or a full file path
        (path#"quoted words" for a feedback log row, which never drifts; path:line for one line). Each id must exist; a line with no src shows a red "no source" chip.
        idea_groups (plan 44fc4979 s7, the owner's pick "By meaning", rule B2 chunks of 4): when idea has over 4
        lines, name its sub-groups in order, [{"head": a short heading that starts with an information word,
        "count": lines in it, 1 to 4}], counts adding up to the idea lines; the page heads each group with it.
        source: the command id the dashboard gave you when it asked for a plan from a session."""
        try:
            plan_id = await asyncio.to_thread(inbox.plan_start, title, text, note, parts, source, harness)
        except ValueError as e:
            return f"Not opened: {e}"
        plan = await asyncio.to_thread(inbox.store.get, f"plans/{plan_id}")
        return f"Opened plan {plan_id} at version {plan.get('current', 0)}." + (NO_BOARD if parts and not parts.get("board") else "")

    @mcp.tool()
    async def plan_version(note: str, text: str = "", plan_id: str = "", parent: int = -1, parts: dict | None = None,
                           phase: str = "", order: str = "", harness: list | None = None, patch: dict | None = None) -> str:
        """Post the next version of the plan (the whole text, markdown, or for a plan with parts the whole six parts).
        Only when the plan's data changes; a step moving is step_update. note: one line on what changed and which
        answers or message caused it. plan_id: this session's plan when empty. parent: the version it grows
        from; leave it out for the current one, or give an older one when the owner reopened an answer (a branch).
        phase: explore, build, verify, remove, optimize or done. Only the owner moves a phase, forward or back. A move
        from the page's phase buttons is recorded by the bridge, not here; when the owner orders a move in a message,
        call this with phase and order (the owner's words), and leave text and parts out for a plain
        version that keeps the data. harness: the whole harness list, each {"id": "h1", "item", "kind": "tool" or
        "check"}: the tools and context each step needs, and each step's check; the owner approves every item on the
        page. Left out, the list stays as it was. parts.board (see plan_start): send it with every parts version;
        a version that drops the board its parent had is refused. Before each version, read the board again against
        the goal, the steps and the step results, and adjust What for, Idea and the features (the owner's words,
        2026-11-16: "in new version you should look back and adjust the What for, Idea and 8 features ... Don't let
        the dashboard out of date in any kind").
        patch (instead of parts): only what changes, put into the current version: a whole part ("goal": "..."),
        text added to goal, summary or cite ({"goal": {"append": "..."}}),
        steps by id ({"steps": {"s3k": {"does": "..."}}}; needs: the step ids that must be done first, [] for any
        time, null for every step before it), rules, lessons or leftover by index ({"rules": {"27":
        {"rule": "..."}}}; the next index adds one), board keys ({"board": {"glossary": [...]}}). A patch never removes
        an item. No text is cut on save: a text over its limit (rule 2,000, step does 3,000, goal 40,000) is refused."""
        plan_id = plan_id or ((await asyncio.to_thread(inbox.open_plan)) or {}).get("id", "")
        if not plan_id:
            return "No plan in this session. Open one with plan_start."
        try:
            n = await asyncio.to_thread(inbox.plan_version, plan_id, text, note, None if parent < 0 else parent, None, parts,
                                      "", phase, order, harness, patch)
        except ValueError as e:
            return str(e)
        out = f"Saved version {n} of plan {plan_id}. Questions asked from now on are round {n}."
        saved = (await asyncio.to_thread(inbox.store.get, f"planVersions/{plan_id}_v{n}")) or {}
        if saved.get("parts") and not saved["parts"].get("board"):
            out += NO_BOARD
        elif saved.get("parts"):
            was = ((await asyncio.to_thread(inbox.store.get, f"planVersions/{plan_id}_v{saved.get('parent')}")) or {}).get("parts") or {}
            if was.get("board") == saved["parts"]["board"] and (was.get("goal") != saved["parts"]["goal"] or was.get("steps") != saved["parts"]["steps"]):
                out += (" The goal or the steps changed but the board did not: read What for, Idea and the features "
                        "again and post a version that adjusts them, if they no longer match.")
        split = saved.get("phaseMove", {}).get("harness")
        if split:
            out += (" Build uses only the approved harness items: " + (", ".join(split["approved"]) or "none")
                    + ". Not approved, left out of Build: " + (", ".join(split["notApproved"]) or "none") + ".")
        return out

    @mcp.tool()
    async def step_update(step_id: str, state: str, reply: str, plan_id: str = "", check_command: str = "",
                          evidence: list[str] | None = None, built: list[str] | None = None,
                          numbers: list[dict] | None = None, tests: list[dict] | None = None,
                          not_done: list[dict] | None = None) -> str:
        """Report on one step of the plan: state next, now, done or failed, and your reply (what was done, the
        numbers, what is open). A step version; never a plan version. Questions asked while a step is now join it.
        check_command: propose one PowerShell command that checks this step (run in the plan's folder, 10 min max,
        exit 0 = pass). The bridge runs it only after the owner ticks it on the page, on each done report and on the
        page's Run check; a non-zero exit after done turns the step failed.
        Done needs a receipt (F4): the step shows "checking" until the bridge settles it: the ticked check exits 0, or
        (no ticked check) the LLM check passes the pictures -> done with its receipt; a failing check or a picture
        check that says fail -> failed. With neither a ticked check nor a picture, or when the picture check is unclear
        or a check cannot run, the bridge asks the owner in the inbox and the owner's answer settles it (C). With the
        plan's Auto-tick on, a proposed check is ticked by itself.
        After every done or failed report, post plan_revise for the step before another step reports now (B).
        evidence: on a done report, the paths of the pictures that show the step's feature working (screenshots,
        renders), taken before reporting; the owner wants pictures, not text. None attached: the bridge starts a
        picture run.
        The run report card (required on done, the owner's pick "A + exact report fields"):
        built: short lines, what was built (files, commit).
        numbers: [{"metric", "before", "after", "how"}]: each measured number, before and after ("" when none), and how
        it was measured; at least one on done.
        tests: [{"method", "result"}]: each test or check run and its result ("pytest tests/x.py", "16 pass"); at least
        one on done.
        not_done: [{"item", "fix"}]: what is not done and the suggestion or question to solve it."""
        plan_id = plan_id or ((await asyncio.to_thread(inbox.open_plan)) or {}).get("id", "")
        if not plan_id:
            return "No plan in this session."
        try:
            report = {"built": built, "numbers": numbers, "tests": tests, "not_done": not_done}
            n = await asyncio.to_thread(inbox.step_update, plan_id, step_id, state, reply, check_command, evidence, report)
        except ValueError as e:
            return str(e)
        out = f"Saved step version {n} of {step_id} ({state})."
        if state in ("done", "failed"):
            mine = inbox.last_result or {}
            from .results import read
            last = ((await asyncio.to_thread(read, inbox.store, plan_id, step_id, mine.get("id", ""))).get("versions") or [{}])[-1]
            if last.get("receiptBy") == "owner":
                out += (" No ticked check and no picture: the step waits as checking and the bridge asked the owner in "
                        "the inbox (tick, I checked it, or not done). Do not ask again.")
            if not mine.get("shown", True):
                out += f" It is run {mine.get('run')}'s own result; the step shows another run's, so no revise is due."
            else:
                out += (f" Now post the revise for {step_id} (plan_revise): read this result against the later steps; "
                        "steps=None when they stay as they are (every step keeps its version), else a patch of the later "
                        "steps, with why. The next step does not start before it.")
        return out

    @mcp.tool()
    async def plan_revise(step_id: str, why: str, steps: dict | None = None, plan_id: str = "") -> str:
        """The revise after a step's done or failed report (the owner, 2026-11-25: "any work will change the plan and
        show it out, so the step in future will have the flexible the adjust due to previous step result"). Required
        after every done or failed step_update, before another step reports now. Read the step's result against the
        steps after it. why: one line, what in the result keeps or changes them. steps: None when nothing changes (no
        plan version; every step keeps its version), else a patch of the later steps by id ({"s4": {"does": "..."}};
        a new id adds a step at the end). Only steps after step_id; never the step itself or an earlier one. The page
        shows each revise under the step and each changed step's version before and after."""
        plan_id = plan_id or ((await asyncio.to_thread(inbox.open_plan)) or {}).get("id", "")
        if not plan_id:
            return "No plan in this session."
        try:
            return await asyncio.to_thread(inbox.plan_revise, plan_id, step_id, why, steps)
        except ValueError as e:
            return str(e)

    @mcp.tool()
    async def headline(now: str, next: str = "", done: int | None = None, total: int | None = None,
                       eta_minutes: float | None = None) -> str:
        """While a dashboard run works in this session: set its headline on the owner's Runs tab. Call it when the run
        starts and again at least every 5 minutes, and when the work moves on. now: what you are doing now; next: what
        comes next. Heavy work also gives done and total (units: files, tests, steps; the page shows done/total and %)
        and eta_minutes (minutes left; the page shows the clock time). A headline older than 5 minutes shows as stale."""
        try:
            h = await asyncio.to_thread(inbox.headline, now, next, done, total, eta_minutes)
        except ValueError as e:
            return str(e)
        return f"Headline set on run {h['run']}."

    @mcp.tool()
    async def job_start(command: str, name: str = "", cwd: str = "", expect_minutes: float = 0,
                        target_box: str = "", target_what: str = "") -> str:
        """Start a long job detached (F9): any job you expect to run over about 20 minutes (a render, a build, a
        benchmark, a training run). It runs outside this session, so a stopped, killed or handed-off session leaves
        it going, and the owner's Runs tab shows it under Detached jobs. command: one PowerShell command line (sh on
        Linux); cwd: its folder (this session's folder when empty); expect_minutes: your estimate.
        The job writes out.log (all output), progress.json (a beat every 15 s, the last line) and, when it ends, the
        done marker done.json (exit code). To show done / total, print lines like "PROGRESS 12/40 rendering" or
        "PROGRESS 30% note". Returns the job id and the three file paths: read them to follow the job.
        target_box: the box the job's work really runs on when that is another box (a script here that calls the
        Ollama of "linux" through a tunnel: target_box="linux"); target_what: what it does there, one line ("qwen3:14b,
        1100 s116 items"). The page then shows the job as work in progress on that box (its Runs chip and Bridge
        health); untagged calls show there only as "not tagged" load (the owner, 2026-12-03, "A + C")."""
        from . import jobs

        def go():
            run = inbox.running_command() or {}
            meta = {"sessionId": inbox.session_id, "machine": inbox.machine, "runId": run.get("id"),
                    "planId": run.get("planId") or (inbox.open_plan() or {}).get("id"), "stepId": run.get("stepId")}
            if str(target_box or "").strip():
                meta.update(targetBox=str(target_box).strip()[:60], targetWhat=" ".join(str(target_what or "").split())[:200])
            job = jobs.start(command, cwd or inbox.cwd, name, expect_minutes, meta)
            row = {k: job.get(k) for k in ("id", "name", "command", "cwd", "startedAt", "expectMinutes", "dir", "out",
                                           "progress", "doneMarker")}
            store.put_many({f"jobs/{job['id']}": {**row, **meta, "state": "starting"}})
            return job

        try:
            job = await asyncio.to_thread(go)
        except (ValueError, OSError) as e:
            return f"Job not started: {e}"
        return json.dumps({"id": job["id"], "out": job["out"], "progress": job["progress"],
                           "doneMarker": job["doneMarker"]}, ensure_ascii=False)

    # Records with ids (plan bf73af63 F1, the owner's pick "Best"): the knowledge base sessions write and read.
    from .records import Records, Refused, TYPES as RECORD_TYPES

    records = Records(store, by=inbox.session_id)

    @mcp.tool()
    async def record_add(type: str, text: str, words: str = "", why: str = "", outcome: str = "", source: str = "",
                         area: str = "", plan: str = "", step: str = "", files: list[str] | None = None,
                         supersedes: list[str] | None = None, duplicate_of: str = "", new: bool = False,
                         new_reason: str = "") -> str:
        """Add a record to the knowledge base; returns its id (dec:N, att:N, les:N, rule:N, find:N).
        type: dec (a decision given to you: put the owner's exact words in words), att (an attempt: record it when you
        build a design and again with outcome accepted or rejected and why), les (a lesson), rule, find (a finding).
        Read near records first (record_query). The KB refuses: a repeat of a rejected attempt without new_reason (the
        refusal names its id); a near-duplicate unless duplicate_of=<id> (the same fact, conditions and outcome) or
        new=true (a distinct one). supersedes: ids this record replaces. plan, step, files: what it applies to."""
        try:
            rid = await asyncio.to_thread(records.add, type, text, words_=words, why=why, outcome=outcome, source=source,
                                          area=area, plan=plan, step=step, files=files, supersedes=supersedes,
                                          duplicate_of=duplicate_of, new=new, new_reason=new_reason)
        except (Refused, ValueError) as e:
            return str(e)
        return f"Saved {rid}."

    @mcp.tool()
    async def record_query(about: str = "", type: str = "", id: str = "", status: str = "", k: int = 10) -> str:
        """Find records: about (words or a question; ranked by meaning and words, Ollama on the PC), type (dec, att,
        les, rule, find), status (att: open, accepted, rejected). id: one record whole, with its versions and links.
        Cite the ids you reuse (dec:41) in your reports."""
        if id:
            r = await asyncio.to_thread(records.get, id)
            return json.dumps(r, ensure_ascii=False) if r else f"No record {id}."
        got = await asyncio.to_thread(records.search, about, type, max(1, min(k, 50)), status)
        rows = [{"id": r["id"], "type": RECORD_TYPES[r["type"]], "status": r.get("status"), "v": len(r.get("versions") or [1]),
                 "text": r["text"][:500], "words": r.get("words", "")[:300], "why": r.get("why", ""), "source": r.get("source", ""),
                 "meaning": r.get("meaning")} for r in got["results"]]
        return json.dumps({"how": got["how"], "results": rows}, ensure_ascii=False)

    @mcp.tool()
    async def record_edit(id: str, text: str = "", words: str = "", note: str = "", outcome: str = "", why: str = "") -> str:
        """A new version of a record, v(n+1); the old versions stay. A rule or a decision needs the owner's exact words
        for this version (words). An attempt's outcome: open, accepted or rejected, with why."""
        try:
            n = await asyncio.to_thread(records.edit, id, text, words, note, outcome, why)
        except ValueError as e:
            return str(e)
        return f"Saved {id} v{n}."

    @mcp.tool()
    async def plan_get(plan_id: str = "", part: str = "") -> str:
        """Read the plan as it is now: the current version's six parts, the harness (approved: the owner ticked it and
        its text is unchanged) and each step's last state. Read it before changing the plan or working on a step when
        the conversation does not hold it. plan_id: this session's plan when empty. part: one part only (goal,
        summary, rules, lessons, leftover, steps, board, harness) to keep the reply small."""
        plan_id = plan_id or ((await asyncio.to_thread(inbox.open_plan)) or {}).get("id", "")
        if not plan_id:
            return "No plan in this session."
        try:
            got = await asyncio.to_thread(inbox.plan_get, plan_id, part)
        except ValueError as e:
            return str(e)
        return json.dumps(got, ensure_ascii=False, separators=(",", ":"))

    @mcp.tool()
    async def plan_switch(to: str, change: str, why: str, ctx: Context) -> str:
        """In a Q&A or an Action message, when the plan needs a change: ask the owner to switch the message to another
        kind (goal, step, rule or lesson). change: the exact change you would make (the owner sees it as the draft).
        Waits for the answer; only after the owner confirms may you post plan_version."""
        try:
            item_id = await asyncio.to_thread(inbox.ask_switch, to, change, why)
        except ValueError as e:
            return str(e)
        text = await wait_for(item_id, MAX_WAIT_MINUTES, ctx)
        ok = await asyncio.to_thread(inbox.confirm_switch, item_id)
        return text + ("\nThe owner confirmed the switch: make the change now with plan_version." if ok else
                       "\nNo switch: answer only, change nothing.")

    @mcp.tool()
    async def inbox_suggest(title: str, suggestion: str) -> str:
        """Post a suggestion for the owner to accept or decline. Does not wait."""
        item_id = await asyncio.to_thread(inbox.post, "suggestion", title, suggestion)
        replies = await asyncio.to_thread(inbox.other_replies, item_id)
        return "\n".join([f"Posted suggestion {item_id}.", *replies])

    @mcp.tool()
    async def inbox_result(title: str, summary: str, files: list[str] | None = None, step: str = "", plan_id: str = "",
                           edit_of: str = "", changes: list[dict] | None = None, report: dict | None = None,
                           written: list[dict] | None = None, new: bool = False) -> str:
        """Post a result for the owner to review. Does not wait. summary: the work itself, shown in full as Done on the
        card: what was done, what was not, the numbers (never a reword of the question or a summary of the chat; the
        owner, 2026-11-27: "the inbox must always show what has been done and need to review").
        changes: one row per file, {"file": full path, "changed": one short line of what changed in it, "check": one
        short line of what the owner reviews there, "quote": the exact changed text of the file as it is now, copied
        from the file (several excerpts split by a line holding only ...; up to 6000 characters)}; the card shows the
        two lines under the file's link and the quote in its folded Quote section, one folded part per file, sorted
        by file (the owner, 2026-11-28). The bridge refuses a quote not found in the file, and a text file with no
        quote; an image, a binary or a deleted file takes no quote.
        written: the Written section, the first on the card (the owner, 2026-11-29): one row per part you wrote (a
        story, a chapter, a document section), {"title": its name, "file": full path, "from": first line, "to": last
        line}; the bridge reads the text from the file and shows it whole. Name every part the step was to write, also
        one an earlier version of the file already held: the owner reviews the writing itself, not the diff. Required
        for each .md or .txt file in changes; a part's file needs its changes row; 20000 characters per result.
        report (required): the Result section, the owner's report layout (2026-11-28): {"status": "Completed" |
        "Needs Your Input" | "Failed", "bottom_line": 1 to 2 plain sentences (what was done, the end result, whether
        anything needs the owner), "created": [file, draft, record or PR], "updated": [what was modified + count],
        "sent": [messages sent, runs or tasks started], "decisions": [each choice you made yourself and why, or an edge
        case handled], "skipped": [{"item": what was skipped or flagged, "fix": the suggestion or question that solves
        it}], "next": what happens next automatically, or "Task closed, no further runs scheduled"}. Empty lists show
        "None". Run, Time and Timestamp are filled by the bridge. Needs Approval lists the questions you ask on this
        result with inbox_ask(review=<this result id>); a question is never repeated in the report. Every path in
        files needs its row (the owner, 2026-11-27: "show me a short summarize what is changed in the files and what
        need to review so I can check via the file link").
        One result per item (F12): a result on a plan step (step, default: this dashboard run's step) edits its own run's
        card (one card per run of a step), which keeps the earlier text as a version and opens again for review. No step: edit_of=<result id>
        edits that result. Neither, after the owner answered a review: that review (its parent) is updated, never a
        second one; new=true only for separate work that needs its own card."""
        if not report:
            return ("Not posted: send report={status, bottom_line, created, updated, sent, decisions, skipped, next} "
                    "(the Result section; reload the tool list if your copy of inbox_result has no report field).")
        try:
            clean_result_report(report)
        except ValueError as e:
            return f"Not posted: {e}"
        missing = missing_changes(files, changes)
        unquoted = missing_quotes(changes)
        if not missing and unquoted:
            return ("Not posted: every text file needs its quote, the exact changed text as it is in the file now (one "
                    "string in its changes row, excerpts split by a line holding only ...); missing: " + ", ".join(unquoted))
        if missing:
            return ("Not posted: every file needs its changes row; send the argument changes=[{\"file\": full path, "
                    "\"changed\": one short line, \"check\": one short line, \"quote\": the exact changed text}] "
                    "(a list beside files; reload the tool list "
                    "if your copy of inbox_result has no changes field); missing: " + ", ".join(missing))
        unwritten = missing_written(changes, written)
        if unwritten:
            return ("Not posted: every .md or .txt file in changes needs its written parts, so the owner reads the "
                    "writing on the card; send written=[{\"title\": name of the part, \"file\": full path, \"from\": first "
                    "line, \"to\": last line}] (reload the tool list if your copy of inbox_result has no written field); "
                    "missing: " + ", ".join(unwritten))
        try:
            item_id, n = await asyncio.to_thread(inbox.result, title, summary, files, plan_id, step, edit_of, None, changes,
                                                 False, report, written, new)
        except ValueError as e:
            return f"Not posted: {e}"
        replies = await asyncio.to_thread(inbox.other_replies, item_id)
        head = f"Edited result {item_id} (v{n}) for review." if n > 1 else f"Posted result {item_id} for review."
        return "\n".join([head, *replies])

    @mcp.tool()
    async def inbox_withdraw(item_id: str, reason: str) -> str:
        """Withdraw your own open question when it is moot (answered elsewhere, the work changed): it leaves the owner's
        "waiting for you" with your reason. Only the session that asked, or the one holding its plan now."""
        why = await asyncio.to_thread(inbox.withdraw, item_id, reason)
        return why or f"Withdrew {item_id}."

    # The archiver (archiver.py; the owner's choice, 2026-11-06: "the bridge checks for free and wakes the archiver only
    # when needed, with the archiver in Auto"). Only the archiver session calls these two.
    from .archiver import Hand
    from .config import data_dir

    hand = Hand(data_dir() / "runs" / "archiver", inbox.session_id)

    @mcp.tool()
    async def archiver_wait() -> str:
        """For the archiver session only. Waits (no tokens) until the bridge asks you to archive or unarchive a
        session, or ARCHIVER_WAIT seconds pass; then returns the ask as JSON, or "nothing". Call it again after each
        answer, forever."""
        ask = await asyncio.to_thread(hand.take, ARCHIVER_WAIT)
        return json.dumps(ask) if ask else "nothing"

    @mcp.tool()
    async def archiver_report(cid: str, action: str, ok: bool, note: str = "", app_session: str = "") -> str:
        """For the archiver session only. Report one ask: cid and action from the ask, ok true when the session was
        archived (or unarchived), else ok false and note why (busy, pinned, open on screen, no match, refused).
        app_session: the app's session id you acted on (local_...)."""
        await asyncio.to_thread(hand.report, cid, action, ok, note, app_session)
        return "Reported. Call archiver_wait again."

    step("ready")
    if slog is not None:
        threading.Thread(target=slog.trim, daemon=True).start()
    mcp.run("stdio")
