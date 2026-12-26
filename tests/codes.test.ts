import { describe, expect, it } from "vitest";
import { CODES, atKey, atScore, byAt, fzf, ghost, ghostWord, isCode, newestPast, optionPick, hashPicks, parse, pastId, type Past } from "../web/src/codes";
import { left, limitFacts, limitRows, tone } from "../web/src/limits";

// Codes in the Ctrl + Space box (the owner's idea, 2026-12-21): "/r <prompt> can direct start a new session with the
// input prompt", "/p <prompt> start a new plan with input prompt"; pick B "/r @folder <prompt>, with the last folder
// used when @ is left out"; "history search and auto complete like using terminal in linux".
describe("what is typed", () => {
  it("plain text is not a code, so the menu searches tabs as before", () => {
    expect(isCode("plans")).toBe(false);
    expect(parse("start a plan")).toBeNull();
    expect(parse(" /r x")).toBeNull();
  });
  it("/ alone and a code before its space list the codes", () => {
    expect(parse("/")).toEqual({ mode: "list", typed: "" });
    expect(parse("/r")).toEqual({ mode: "list", typed: "r" });
    expect(parse("/zz top")).toEqual({ mode: "list", typed: "zz" });
  });
  it("/r and /p take @folder then the prompt; no @ leaves the folder to the last one used", () => {
    expect(parse("/r fix the login page")).toEqual({ mode: "code", code: "r", at: null, atOpen: false, rest: "fix the login page" });
    expect(parse("/p @cc plan the codes")).toEqual({ mode: "code", code: "p", at: "cc", atOpen: false, rest: "plan the codes" });
    expect(parse("/r @c")).toEqual({ mode: "code", code: "r", at: "c", atOpen: true, rest: "" });
    expect(parse("/r @cc line one\nline two")).toMatchObject({ at: "cc", rest: "line one\nline two" });
  });
  it("an @ later in the prompt is prompt text, not a target", () => {
    expect(parse("/r mail me @home")).toMatchObject({ at: null, rest: "mail me @home" });
    expect(parse("/o @home")).toMatchObject({ code: "o", at: null, rest: "@home" });
  });
  it("/? needs no space; !! is the last command again; /v is no code any more", () => {
    expect(parse("/v")).not.toMatchObject({ code: "v" });
    expect(parse("/?")).toMatchObject({ mode: "code", code: "?" });
    expect(parse("!!")).toEqual({ mode: "bang" });
  });
  it("every code is listed once with how to type it", () => {
    expect(CODES.map((c) => c.code)).toEqual(["r", "p", "a", "s", "o", "h", "u", "rp", "?"]);
    // /rp (the owner, 2026-12-23): a code of its own, not /r with the prompt "p"; "/r p" is still a start
    expect(parse("/rp")).toEqual({ mode: "code", code: "rp", at: null, atOpen: false, rest: "" });
    expect(parse("/r p")).toMatchObject({ mode: "code", code: "r", rest: "p" });
    for (const c of CODES) expect(c.use.startsWith("/" + c.code)).toBe(true);
  });
});

describe("@word names a row", () => {
  const folders = [{ n: "cc-tools" }, { n: "cc" }, { n: "phetho tactics" }, { n: "ChoiNao" }];
  it("the same name wins over a name that only starts with it", () => {
    expect(byAt(folders, "cc", (f) => [f.n]).map((x) => [x.row.n, x.hit])).toEqual([["cc", true], ["cc-tools", true], ["phetho tactics", false], ["ChoiNao", false]]);
  });
  it("letter case, - and _ do not count; a name with spaces is filled in as one word", () => {
    expect(atScore("CHOINAO", ["ChoiNao"])).toBe(0);
    expect(atScore("phetho_tac", ["phetho tactics"])).toBe(1);
    expect(atKey("phetho tactics")).toBe("phetho_tactics");
    expect(atScore(atKey("phetho tactics"), ["phetho tactics"])).toBe(0);
  });
  it("no @word names every row; a word in no row names none", () => {
    expect(byAt(folders, "", (f) => [f.n]).every((x) => x.hit)).toBe(true);
    expect(byAt(folders, "zzz", (f) => [f.n]).some((x) => x.hit)).toBe(false);
  });
  it("an id start names its row", () => expect(atScore("9a4d89", ["9a4d89bf12039a00", "Turn preview"])).toBe(1));
});

describe("/a: an option by its number", () => {
  const opts = [{ label: "A. Tab fills" }, { label: "B. Tab picks" }];
  it("a number picks that option", () => expect(optionPick("2", opts)).toEqual({ labels: ["B. Tab picks"] }));
  it("other text is a typed answer", () => { expect(optionPick("use A", opts)).toBeNull(); expect(optionPick("2 because", opts)).toBeNull(); });
  it("a number with no option is refused, never sent as text", () => expect(optionPick("3", opts)).toEqual({ error: "no option 3: the question has 2" }));
  it("two numbers only where the question takes more than one", () => {
    expect(optionPick("1, 2", opts)).toEqual({ error: "this question takes one option" });
    expect(optionPick("1, 2", opts, true)).toEqual({ labels: ["A. Tab fills", "B. Tab picks"] });
  });
  it("a question without options takes a number as text", () => expect(optionPick("2", [])).toBeNull());
});

describe("history", () => {
  const past: Past[] = [
    { id: "1", text: "/r @cc fix the inbox count", target: "session in cc", at: "2026-12-20T10:00:00Z" },
    { id: "2", text: "/r @cc fix the town tags", target: "session in cc", at: "2026-12-21T10:00:00Z" },
    { id: "3", text: "/o Phe Tho", target: "project", at: "2026-12-21T09:00:00Z" },
  ];
  it("the grey suggestion is the newest command that starts the same way", () => {
    expect(ghost("/r @cc fix", past)).toBe(" the town tags");
    expect(ghost("/R @CC FIX the inbox", past)).toBe(" count");
    expect(ghost("/o", past)).toBe(" Phe Tho");
  });
  it("no suggestion for plain text, for a full command or with no match", () => {
    expect(ghost("fix", past)).toBe("");
    expect(ghost("/o Phe Tho", past)).toBe("");
    expect(ghost("/s", past)).toBe("");
    expect(ghost("", past)).toBe("");
  });
  it("Ctrl + Right takes one word of it", () => { expect(ghostWord(" the town tags")).toBe(" the"); expect(ghostWord("tags")).toBe("tags"); });
  it("newest first", () => expect(newestPast(past).map((p) => p.id)).toEqual(["2", "3", "1"]));
  it("one record per command text, an id safe for thousands of texts", () => {
    expect(pastId("/r x")).toBe(pastId("/r x"));
    const ids = new Set<string>();
    for (let i = 0; i < 5000; i++) { const id = pastId(`/r @cc task number ${i} ${"é".repeat(i % 7)}`); expect(id).toMatch(/^c[0-9a-f]{8}[0-9a-z]+$/); ids.add(id); }
    expect(ids.size).toBe(5000);
  });
  it("fzf search words: fuzzy, 'exact, ^start, end$, !without", () => {
    const t = "/r @cc fix the town tags";
    expect(fzf(t, "fxtwn")).toBe(true);
    expect(fzf(t, "'town")).toBe(true);
    expect(fzf(t, "'twn")).toBe(false);
    expect(fzf(t, "^/r tags$")).toBe(true);
    expect(fzf(t, "^/o")).toBe(false);
    expect(fzf(t, "town !inbox")).toBe(true);
    expect(fzf(t, "!town")).toBe(false);
    expect(fzf(t, "")).toBe(true);
    expect(fzf(t, "TOWN")).toBe(true);
  });
});

describe("/? help", () => {
  it("every code has an example that is that code", () => {
    for (const c of CODES) {
      const p = parse(c.eg);
      expect(c.args ? parse(c.eg + " ") ?? p : p, c.eg).toMatchObject({ mode: "code", code: c.code });
    }
  });
});

// /u (the owner, 2026-12-21: "for the / commands I need another / command to check the usage"; picks "Plan limits",
// "A. Rows in the box"): the limit windows of every plugged box as rows, each with its share used and its reset.
describe("/u plan limits", () => {
  const now = Date.parse("2026-12-21T16:03:00Z");
  const when = (iso: string) => iso.slice(0, 16);
  const pc = { box: "PC", got: { plan: "pro", extraUsage: false, checkedAt: "2026-12-21T16:02:53+00:00", windows: [
    { key: "five_hour", label: "5-hour window", percent: 32, resetsAt: "2026-12-21T20:00:00+00:00" },
    { key: "seven_day", label: "weekly, all models", percent: 25, resetsAt: "2026-12-27T14:00:00+00:00" },
  ] } };
  it("/u needs no space and takes no words", () => {
    expect(parse("/u")).toMatchObject({ mode: "code", code: "u" });
    expect(parse("/u now")).toMatchObject({ mode: "code", code: "u" });
  });
  it("one row per window: the share used, the time left and the reset, under the box's name", () => {
    expect(limitRows([pc], when, now)).toEqual([
      { id: "u-PC-five_hour", label: "5-hour window", tag: "PC", value: "32% used", pct: 32, tone: "ok", sub: "3 h 57 min left · resets 2026-12-21T20:00" },
      { id: "u-PC-seven_day", label: "weekly, all models", tag: "PC", value: "25% used", pct: 25, tone: "ok", sub: "5 d 21 h left · resets 2026-12-27T14:00" },
    ]);
  });
  it("the bar colour follows the Spend panel: under 50, 50 to 80, 80 and over; a share past 100 fills the bar and no more", () => {
    expect([0, 49.9, 50, 79.9, 80, 100].map(tone)).toEqual(["ok", "ok", "warm", "warm", "hot", "hot"]);
    const over = limitRows([{ box: "PC", got: { ...pc.got, windows: [{ key: "five_hour", label: "5-hour window", percent: 104, resetsAt: null, locked: "limit reached" }] } }], when, now)[0];
    expect(over).toMatchObject({ pct: 100, value: "100% used", tone: "hot", sub: "locked: limit reached" });
  });
  it("a box that did not answer, or reports no window, keeps a row that says so", () => {
    const rows = limitRows([pc, { box: "Linux", error: "its bridge does not answer" }, { box: "Mac", got: { ...pc.got, windows: [] } }], when, now);
    expect(rows.map((r) => `${r.tag}: ${r.label}`)).toEqual(["PC: 5-hour window", "PC: weekly, all models", "Linux: no answer", "Mac: no limit window"]);
    expect(rows[2].sub).toBe("its bridge does not answer");
    expect(new Set(rows.map((r) => r.id)).size).toBe(rows.length);
  });
  it("the facts name each box that answered, and the bar legend; none when no box answered", () => {
    const f = limitFacts([pc, { box: "Linux", error: "off" }], when);
    expect(f).toContain("- PC: plan pro · extra usage off · checked 2026-12-21T16:02");
    expect(f).not.toContain("Linux");
    expect(f).toContain("green under 50% used");
    expect(limitFacts([{ box: "Linux", error: "off" }], when)).toBe("");
    expect(left("2026-12-21T16:00:00Z", now)).toBe("reset passed");
  });
});

describe("/r #project: the projects a free session asks", () => {
  const projects = [{ id: "choinao", name: "ChoiNao" }, { id: "ph-th-tactics", name: "Phế Thổ Tactics" }, { id: "kai", name: "core" }];
  it("the #words before the prompt name projects by id or name, once each, in order", () => {
    expect(hashPicks("#choinao #ph-th report what is open", projects)).toEqual({ ids: ["choinao", "ph-th-tactics"], unknown: [], rest: "report what is open" });
    expect(hashPicks("#core #kai #Phế_Thổ_Tactics go", projects)).toEqual({ ids: ["kai", "ph-th-tactics"], unknown: [], rest: "go" });
  });
  it("no # at the start leaves the prompt as it is; a # later is prompt text", () => {
    expect(hashPicks("fix issue #12 in choinao", projects)).toEqual({ ids: [], unknown: [], rest: "fix issue #12 in choinao" });
    expect(hashPicks("#choinao fix issue #12", projects)).toEqual({ ids: ["choinao"], unknown: [], rest: "fix issue #12" });
  });
  it("a #word that names no project is told, never dropped", () => {
    expect(hashPicks("#nope #choinao go", projects)).toEqual({ ids: ["choinao"], unknown: ["nope"], rest: "go" });
    expect(hashPicks("#choinao", projects)).toEqual({ ids: ["choinao"], unknown: [], rest: "" });
  });
});
