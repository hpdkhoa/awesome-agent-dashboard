// The Report leader's ask (the owner, 2026-12-24: "the leader will be the main interact agent which user can ask this
// leader to get the report from other projects"; his pick "A. Leader reads the records (Recommended)": one run, read-only,
// that reads each project's records itself). The ask starts a free session (no plan, no project), the only kind the
// bridge lets read every project's knowledge base (projects.py: the project map at its start, record_query(project=...)).
// Its answer comes back as a result card in the inbox, which the hall's ask box lists under the question.
// His added note "User can ask the leader to ask for latest work report of each project via spawn 1 sub-agent inside
// the specific project. Only 1 sub-agent spawn at one time" is the bridge tool project_report (the owner, 2026-12-25:
// "Create the new bridge tool now"; bridge projects.py start_report): one read-only reporter inside one project, one at
// a time. Cut again (the owner, 2026-12-29: "no run sub agent for all plans, only active running plan got a sub agent to
// ask, the rest read from log, data and then report directly start from latest active down to unactive ones"): the
// leader's first call is project_report(project="all"), every project's report from the data with no run, in that
// order; a reporter goes only into a plan with a run going now (the bridge refuses the rest: projects.py start_report).
// the one-press ask of the box's "Status report" button (the owner, 2026-12-25: "box and report dialog to report the status or ask the leader to report")
export const STATUS_ASK = "Report the status of every project: its latest work with the date, its open plans, and what waits for me.";
export const LEADER_HEAD = "You are the Report leader of this dashboard";

export const leaderPrompt = (ask: string) => `${LEADER_HEAD}: the owner asks you for a report across his projects.

Rules of this run:
- Read-only. Change no file, start no build, no job and no other agent, write no record. You only read and report.
- Your first message carries the project map (one line per project). Read a project's knowledge base with record_query(project="<id>", about="<the question>"), and a record whole with record_query(project="<id>", id="<record id>").
- Read only the projects the question needs; when it names none, read every project on the map.
- Report only what the records and the map say. Where a project has no record on the question, write "no record". Never guess.
- For a status or latest work report, first call project_report(project="all"): it returns every project's report written from the dashboard's data and run log, with no run, in the order to report: work going now first, then the latest work, idle projects last. Keep that order and those lines. Archived plans are not in it.
- A reporter (sub-agent) goes only into a plan that has a run going now. The answer of project_report(project="all") names each one with its call: project_report(project="<id>", plan="<plan id>", question="<what he asks>"). Send them one at a time, one call after another; a call that says "Still going" is continued with project_report(id="<the id>"). Put each reporter's lines under its plan, as they came. Send no reporter for any other plan: report it from the data.
- When an answer of project_report starts with "Usage cap:", a usage window is at 90% or more: send no reporter and start no sub-agent (no Agent or Task tool) for the rest of this run; report every project from that answer.
- Read records (record_query) only for what the question asks beyond that report. If you have no tool project_report, or it does not take project="all", say so in one line and report from the records.

Your answer:
- Post it once with inbox_result(new=true, title="Report: <the question in at most 8 words>", summary=<the report>, report={...}).
- The summary is the report itself, in bullet points, one line each, one group per project: its latest work with the date, its open plans, what waits for the owner. Put the record id (dec:12, att:3) after each line it comes from. A table needs its |---| row.
- Start with one line that answers the question for all projects together.
- Then end the run. Ask nothing back unless the question cannot be read at all.

The owner's question:
${ask}`;

// the asks sent from this browser, newest first: the run each one started, so the hall can show its state and its answer
export type Asked = { id: string; q: string; at: string };
const KEY = "aad.office.asks";
export const askedList = (): Asked[] => { try { const v = JSON.parse(localStorage.getItem(KEY) ?? "[]"); return Array.isArray(v) ? v.filter((x) => x && typeof x.id === "string" && typeof x.q === "string") : []; } catch { return []; } };
// the checks asked from the UI/UX leader in this browser (her ask box in the gate hall), the same way
const UXKEY = "aad.office.uxasks";
export const uxAskedList = (): Asked[] => { try { const v = JSON.parse(localStorage.getItem(UXKEY) ?? "[]"); return Array.isArray(v) ? v.filter((x) => x && typeof x.id === "string" && typeof x.q === "string") : []; } catch { return []; } };
export const uxAskedAdd = (a: Asked): Asked[] => { const v = [a, ...uxAskedList().filter((x) => x.id !== a.id)].slice(0, 20); try { localStorage.setItem(UXKEY, JSON.stringify(v)); } catch { /* no storage */ } return v; };
export const askedAdd = (a: Asked): Asked[] => { const v = [a, ...askedList().filter((x) => x.id !== a.id)].slice(0, 20); try { localStorage.setItem(KEY, JSON.stringify(v)); } catch { /* no storage */ } return v; };
