import { keyName } from "./keyMap";
import { SHORTCUTS_EVENT, ShortcutPopup } from "./ShortcutMap";
import { BoxTag } from "./boxLook";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useEndLoad } from "./endLoad";
import { SelectAsk } from "./SelectAsk";
import { QUOTE_EVENT, type QuoteAsk } from "./quote";
import { DEFAULT_LAYOUT, fit, gridColumns, loadLayout, maxWidth, MIN_PANEL, saveLayout, type Layout } from "./layout";
import { SettingsSide, SettingsView } from "./Settings";
import { OfficeTab } from "./OfficeTab";
import type { OfficeStart } from "./OfficeWarm";
import { useSettings, type TabId } from "./prefs";
import { signOut } from "firebase/auth";
import { auth, db } from "./firebase";
import { isLocal, localSignOut } from "./local";
import { RECENT_DAYS, isRead, newestFirst, useAgentsAtWork, withAtWork, useInbox, useJobs, useLeft, useMachines, usePager, usePlanInbox, usePlan, usePlanRuns, usePlans, planToShow, useProjects, useRuns, useSessions, useUsage, useWorkTypes, type InboxItem, type Pager, type Plan, type Run, type Session, type Tokens } from "./data";
import { PlaySessions } from "./PlaySessions";
import { BoxChips, JobList, MessageBox, PlanFromSession, RUN_SHOWN, RunList, SearchBox } from "./Runs";
import { type FilterState, FilterMore, ListFilter, typedInto, useHits, useListFilter } from "./ListFilter";
import { wordsOf } from "./filter";
import { useProjectSettings } from "./data";
import { ThreadAgents } from "./RunAgents";
import { defaultOf, projectOf } from "./projectData";
import { inboxFields, namesOf, planFields, runFields, sessionFields } from "./filterFields";
import { type SlimInbox, type SlimRun, type SlimSession, useAllRows, useFilterRows, useRowsById } from "./filterRows";
import { StartDialog, type StartKind } from "./StartDialog";
import { countTab, startCounting } from "./uses";
import { PlanBoard, PlanList, PlanView } from "./Plans";
import { usePush, type PushState } from "./notify";
import { FileViewer, PcText } from "./FileView";
import { SpendChart } from "./Charts";
import { doc, getDoc, useSource } from "./fs";
import { UsageCheck } from "./UsageCheck";
import { noDataText, summary } from "./bridgeHealth";
import { ReportView } from "./Report";
import { HealthPanel, HealthPill, useBridges } from "./Health";
import { MoreMenu } from "./MoreMenu";
import { MENU_EVENT, TabMenu, type MenuAction, type TabEntry } from "./TabMenu";
import type { CodeCtx } from "./CodePane";
import { ItemFind } from "./ItemFind";
import { closeOnLeave, cursorKey, focusBehind, isItemKey, loneAlt, moveCursor, otherPopupOpen, pageKey, pageTop, screenBox } from "./keyNav";
import { rowsFor } from "./views";
import { PersonalTag } from "./ViewSwitch";
import { useOneRow } from "./topFit";
import type { Row as MenuRow } from "./TabMenu";
import { TabHold } from "./TabHold";
import { STACK_AT } from "./layout";
import { TopMenu } from "./TopMenu";
import { pageAddress } from "./planName";
import { PresentWork } from "./Present";
import { SheetBar, SplitOffice, splitClass, togglePresent, toggleSplit, useSplit } from "./Split";

// A tap on a push opens /?item=<inbox id>, /?run=<command id> or /?plan=<plan id> (bridge/agent_bridge/push.py).
const opened = new URLSearchParams(window.location.search);
if ([...opened].length && !opened.get("plan")) window.history.replaceState(null, "", "/");

const PUSH_LABEL: Record<PushState, string> = {
  unsupported: "No notifications in this browser",
  "home-screen": "Notifications: add to Home Screen first",
  off: "Turn on notifications",
  denied: "Notifications blocked in Settings",
  on: "Notifications on",
  "no-key": "Notifications: run push-setup on the bridge",
};
import { Md } from "./Markdown";
import { Section } from "./Section";
import { DigestView, LocalSearch } from "./LocalSearch";
import { RecordsSide, RecordsView, useRecords } from "./Records";
import { ProjectsSide, ProjectsView, useProjectsData } from "./Projects";
import { checkPrompt } from "./ProjectApps";
import { SessionChip, useMoveSession } from "./SessionProject";
import { BigJobList } from "./BigJobs";
import { FREE_SECTION, useBigJobs, useProjectStats } from "./projectData";
import { InboxList, InboxView, cancelPending, isWaiting, shownItem } from "./Inbox";
import { WaitingCards } from "./WaitingCards";
import { usePhone } from "./phone";
import { StorageSide, StorageView } from "./Storage";
import { dt, nf, ago } from "./fmt";
import { shortModel } from "./runTarget";
import { BackToTop } from "./BackToTop";
import { CoordinatorList } from "./Coordinator";
import { pinnedFirst, usePins } from "./pins";
import { DEMO_FULL_EVENT } from "./officeDemo";

const ACTIVE_MS = 5 * 60 * 1000;

export const num = (n: number) =>
  n >= 1e9 ? (n / 1e9).toFixed(2) + "B" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n);
export const usd = (n: number) => "$" + nf(n, { maximumFractionDigits: n < 10 ? 2 : 0 });


const isActive = (s: Session) => Date.now() - Date.parse(s.lastAt) < ACTIVE_MS;
const today = () => new Date().toLocaleDateString("en-CA");
const dedupe = <T extends { id: string }>(rows: T[]) => rows.filter((r, i) => rows.findIndex((x) => x.id === r.id) === i);

// Show more: the next 10 older rows, one read each, never a listener (the owner's words, 2026-11-13).
// The owner (2026-12-15): "the load more is not accessible in the popup, must have an action that at the end of the list
// showed on screen, load 10 more". In the item popup the row loads the next 10 by itself when it comes on screen (a
// scroll, Ctrl + Down or the Down mark reaching the last row). It is a real button too (Tab then Enter, or a press).
// The owner (2026-12-24): "do as infinite scroll effect which hold the view and only load more below": outside the popup
// (the phone lists) the row loads by itself too when a scroll brings it on screen (endLoad.ts).
// The owner (2026-12-25): "In run view, the event auto load more must be disable, just keep the button and user can clip
// the button to manual load": auto off (the Runs tab) leaves the button only, a press or Enter loads the next 10.
function MoreRow<T>({ pager, what, auto = true }: { pager: Pager<T>; what: string; auto?: boolean }) {
  const at = useEndLoad<HTMLLIElement>(pager.more, auto && !pager.done, pager.pages, (el) => !!el.closest(".items-pop"));
  if (pager.done) return <li className="muted small">{pager.pages ? `no older ${what}` : ""}</li>;
  return (
    <li ref={at} className="more-row">
      <button className="load-more-btn" disabled={pager.loading} onClick={pager.more}>
        {pager.loading ? "loading" : `Load 10 more ${what}`}
      </button>
    </li>
  );
}

// the text a list's own filter box searches by plain words: a slim row's title, a plan's title and id
const slimText = (r: { t: string }) => r.t;
const planText = (p: Plan) => `${p.title} ${p.id}`;

export function Dashboard() {
  const [older] = useState(false);
  const liveSessions = useSessions(older);
  // older rows behind Show more, 10 a page (the owner's words, 2026-11-13)
  // sessions and plans: the live list has the same order, so Show more reads after its last row; runs and inbox: the
  // live list is only the open ones, so Show more reads every row from the newest (the open ones are not shown twice)
  const moreSessions = usePager<Session>("sessions", "lastAt", liveSessions);
  const moreRuns = usePager<Run>("commands", "createdAt");
  const moreInbox = usePager<InboxItem>("inbox", "createdAt");
  const livePlans = usePlans();
  const morePlans = usePager<Plan>("plans", "updatedAt", livePlans);
  // every list newest first (the owner's words, 2026-11-14: "I want ordering from latest to older from every where
  // listing session or messages")
  // The owner (2026-12-15): "search in history has given the result but cannot access to that session and need to look
  // after all list popup". A search hit older than the list is read by its id (one read) and opened; it joins the list.
  const [readSessions, setReadSessions] = useState<Session[]>([]);
  const sessions = liveSessions ? newestFirst(dedupe([...liveSessions, ...moreSessions.rows, ...readSessions]), "lastAt") : null;
  const openSession = async (id: string): Promise<boolean> => {
    if (!(sessions ?? []).some((s) => s.id === id)) {
      const s = await getDoc(doc(db, "sessions", id)).catch(() => null);
      if (!s?.exists()) return false;
      const row = s.data() as Session;
      setReadSessions((r) => [...r.filter((x) => x.id !== id), row]);
    }
    setWt("all");
    setPicked(id);
    return true;
  };
  // pinned sessions (pins.ts, this browser only): one older than the list is read by its id once and joins the list
  const [pins, togglePin] = usePins();
  const triedPins = useRef(new Set<string>());
  useEffect(() => {
    if (!liveSessions) return;
    for (const id of pins) {
      if (triedPins.current.has(id) || (sessions ?? []).some((s) => s.id === id)) continue;
      triedPins.current.add(id);
      void getDoc(doc(db, "sessions", id)).then((d) => {
        if (d?.exists()) setReadSessions((r) => [...r.filter((x) => x.id !== id), d.data() as Session]);
      }).catch(() => undefined);
    }
  }, [pins, liveSessions, sessions]);
  const source = useSource(); // which bridges answer now (fs.ts)
  const [startProject, setStartProject] = useState(""); // Start here on the Projects page: the project the form starts on
  const [startFolder, setStartFolder] = useState(""); // + Session in a house of the Office: the folder its plans use
  const [startOffice, setStartOffice] = useState(false); // the form was opened from the Office: it takes the Office's look
  const [startText, setStartText] = useState(""); // Check on an app row of the Projects page: the check written in the Start box
  const [starting, setStarting] = useState<StartKind | null>(null); // D1: the Start popup, open on session or plan
  const [spendDays, setSpendDays] = useState(1); // the spend range: today by default (the owner's words, 2026-11-13)
  const usage = useUsage(spendDays);
  const workTypes = useWorkTypes();
  const machines = useMachines();
  const liveInbox = useInbox();
  useLeft(moreInbox, liveInbox, "inbox");
  const inbox = liveInbox ? newestFirst(dedupe([...liveInbox, ...moreInbox.rows]), "createdAt") : null;
  const liveRuns = useRuns();
  // runs whose turn ended while their agents still work stay in "Runs going now" (the owner's pick, 2026-12-30: "A. All 3 fixes")
  const atWork = useAgentsAtWork();
  const goingRuns = useMemo(() => withAtWork(liveRuns, atWork), [liveRuns, atWork]);
  useLeft(moreRuns, liveRuns, "commands");
  const jobs = useJobs();
  const runs = liveRuns ? newestFirst(dedupe([...liveRuns, ...moreRuns.rows]), "createdAt") : null;
  const [pickedPlan, setPickedPlan] = useState<string | null>(opened.get("plan"));
  const readPlan = usePlan(pickedPlan); // also one behind Show more plans
  const plans = livePlans ? newestFirst(dedupe([...livePlans, ...(readPlan ? [readPlan] : []), ...morePlans.rows]), "updatedAt") : null;
  const [wt, setWt] = useState<string>("all");
  const [picked, setPicked] = useState<string | null>(null);
  // the tab this browser opens on and the tabs it shows (Settings tab, this browser only); a link still opens its own tab
  const [settings] = useSettings();
  // one view (the owner, 2026-12-26: "B. Remove the Personal view"); a link opens its own tab
  const linkTab: TabId | null = opened.get("run") ? "runs" : opened.get("plan") ? "plans" : opened.get("item") ? "inbox" : null;
  const [openTab, setOpenTab] = useState<TabId>(linkTab ?? settings.startTab);
  // the Office's free sessions (walkers, the hall, ships, comets) open their session in the Sessions tab
  const openSessionTab = (id: string) => { void openSession(id).then((ok) => { if (ok) setTab("sessions"); }); };
  // s7 (Split.tsx): in Split and Present the body shows the work tab; with Office open that is the last other tab
  const split = useSplit(openTab);
  const setTab = (t: TabId) => { if (t !== "office") split.leaveFull(); setOpenTab(t); };
  // the Office demo asks for Office fullscreen (officeDemo.ts; the owner, 2026-12-31: "one button click to start the demo feature in fullscreen office view")
  useEffect(() => { const on = () => { setOpenTab("office"); if (split.mode !== "full") split.setMode("full"); }; window.addEventListener(DEMO_FULL_EVENT, on); return () => window.removeEventListener(DEMO_FULL_EVENT, on); }, [split.mode]); // eslint-disable-line react-hooks/exhaustive-deps
  const tab = split.tab;
  const shownTab = (t: TabId) => !settings.hiddenTabs.includes(t);
  useEffect(() => { if (!shownTab(tab)) setTab(shownTab(settings.startTab) ? settings.startTab : "inbox"); }, [settings.hiddenTabs]);
  // s9 (the owner's pick: "Usage counter + walkthrough"): tab opens and presses counted by name only (uses.ts)
  useEffect(() => startCounting(), []);
  useEffect(() => countTab(tab), [tab]);
  // "Ask about this" on words of a plan, a session or a run (SelectAsk.tsx): open the plan or the session whose message
  // box takes the quote, if it is not on screen (the owner's words, 2026-11-10: "when in sessions and run then the cite
  // will direct to the message box")
  const mainRef = useRef<HTMLElement>(null);
  // the owner (2026-12-14), pick "Each tab starts at top": a tab change puts the body (wide) and the page (narrow) at 0
  const firstTab = useRef(true);
  useEffect(() => {
    if (firstTab.current) { firstTab.current = false; return; }
    mainRef.current?.scrollTo({ top: 0 });
    window.scrollTo({ top: 0 });
  }, [tab]);
  const known = useRef<Session[]>([]);
  known.current = sessions ?? [];
  useEffect(() => {
    const go = (e: Event) => {
      const q = (e as CustomEvent<QuoteAsk>).detail;
      if (q.planId) {
        setPickedPlan(q.planId);
        setTab("plans");
      } else if (q.sessionId) {
        setWt("all");
        if (!known.current.some((x) => x.id === q.sessionId)) moreSessions.more(); // older than the last day: the next 10
        setPicked(q.sessionId);
        setTab("sessions");
      }
    };
    window.addEventListener(QUOTE_EVENT, go);
    return () => window.removeEventListener(QUOTE_EVENT, go);
  }, []);
  // the left and right panels: drag to resize, hide and show each (layout.ts), remembered in this browser
  const [layout, setLayout] = useState<Layout>(loadLayout);
  useEffect(() => saveLayout(layout), [layout]);
  const resetLayout = () => setLayout({ ...DEFAULT_LAYOUT });
  // what is drawn for this window (layout.ts fit): panels fold when the window is narrow, widths are cut to what fits
  const [winW, setWinW] = useState(() => window.innerWidth);
  useEffect(() => { const f = () => setWinW(window.innerWidth); window.addEventListener("resize", f); return () => window.removeEventListener("resize", f); }, []);
  const rootPx = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16; // widths are base px (layout.ts)
  const panes = fit(layout, winW, rootPx);
  // s11 (the owner, 2026-12-14: "the left panel can access via keyboard only"; "Phone as now"): wider than 900 px the
  // left panel is never drawn beside the body; its tab's list opens as the item popup (Ctrl + Space, pick a tab; or
  // Ctrl + Backspace). 900 px and narrower keep the panel as before.
  const keyNav = winW > STACK_AT;
  const [itemsOpen, setItemsOpen] = useState(false);
  const shownPanes = { ...panes, ...(keyNav ? { leftHidden: true } : {}) };
  // s11 (the owner: "I want the top can be fold to focus on the body work"; "Strip + waiting count"): kept in this browser
  const [topFolded, setTopFolded] = useState(() => localStorage.getItem("aad.topFolded") === "1");
  useEffect(() => localStorage.setItem("aad.topFolded", topFolded ? "1" : "0"), [topFolded]);
  // the owner (2026-12-15): a popup that closes over another gives the focus to the one behind, never the body
  useEffect(() => focusBehind(document), []);
  // Ctrl + Backspace outside a text box ("Outside text boxes"): the item popup of the tab shown, again
  useEffect(() => {
    if (!keyNav) return;
    const key = (e: KeyboardEvent) => {
      if (!isItemKey(e) || tab === "runs") return;
      e.preventDefault();
      // one popup at a time (the owner, 2026-12-15): not over the Start popup, the menu or any other popup
      if (!otherPopupOpen(document, document.querySelector("aside.items-pop"))) setItemsOpen(true);
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [keyNav, tab]);
  // the owner (2026-12-14): "Ctrl + Up is to scroll up by 1 screen and Ctrl + Down is scroll down by one screen"; every width
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const by = pageKey(e); if (!by) return;
      e.preventDefault();
      const box = screenBox(document);
      const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
      const h = box === document.scrollingElement ? window.innerHeight : box.clientHeight;
      // a hold pages on (the owner, 2026-12-17): the next stop counts from the last stop of this box
      const top = pageTop({ top: box.scrollTop, last: last.box === box ? last.top : null, max: box.scrollHeight - h, h, by, repeat: e.repeat });
      if (top === null) return;
      last.box = box; last.top = top;
      box.scrollTo({ top, behavior: smooth ? "smooth" : "auto" });
    };
    const last: { box: HTMLElement | null; top: number } = { box: null, top: 0 };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  // the owner (2026-12-14), pick "Vim symbols with Alt": Alt + 6 / Alt + 4 line start / end, Alt + G / Alt + Shift + G box
  // top / end, in a text box; Shift with 6 or 4 selects. Editable text (not a text box) uses the browser's own line moves
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const hit = cursorKey(e); if (!hit) return;
      e.preventDefault();
      const box = e.target as HTMLElement;
      if (box instanceof HTMLInputElement || box instanceof HTMLTextAreaElement) { moveCursor(box, hit.to, hit.select); return; }
      const sel = window.getSelection() as (Selection & { modify?: (a: string, d: string, g: string) => void }) | null;
      const back = hit.to === "lineStart" || hit.to === "boxStart";
      sel?.modify?.(hit.select ? "extend" : "move", back ? "backward" : "forward", hit.to.startsWith("line") ? "lineboundary" : "documentboundary");
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  // the owner (2026-12-14): "Alt when inside a text box means out focus of the textbox": a lone Alt leaves the box; the
  // focus goes to the popup or panel around it, else the body, so Escape, Ctrl + Up and Down keep working
  useEffect(() => {
    const alt = loneAlt();
    const down = (e: KeyboardEvent) => alt.down(e);
    const up = (e: KeyboardEvent) => {
      if (!alt.up(e)) return;
      e.preventDefault();
      const box = e.target as HTMLElement;
      const home = box.closest<HTMLElement>("[role=dialog], aside.side, main.main") ?? document.querySelector<HTMLElement>("main.main");
      box.blur();
      if (home && home.tabIndex < 0 && !home.hasAttribute("tabindex")) home.setAttribute("tabindex", "-1");
      home?.focus({ preventScroll: true });
    };
    document.addEventListener("keydown", down, true);
    document.addEventListener("keyup", up, true);
    return () => { document.removeEventListener("keydown", down, true); document.removeEventListener("keyup", up, true); };
  }, []);
  // show or hide a panel; showing one the narrow window folded pins it, and the other one folds instead
  const togglePanel = (side: "left" | "right") => setLayout((l) => {
    const hiddenKey = side === "left" ? "leftHidden" : "rightHidden", pinKey = side === "left" ? "leftPinned" : "rightPinned";
    const otherPin = side === "left" ? "rightPinned" : "leftPinned";
    const isShown = side === "left" ? !panes.leftHidden : !panes.rightHidden;
    return isShown ? { ...l, [hiddenKey]: true, [pinKey]: false } : { ...l, [hiddenKey]: false, [pinKey]: panes.folded.includes(side), [otherPin]: false };
  });
  const drag = (side: "left" | "right") => (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    // the drag starts from the width as drawn, so the edge follows the pointer 1:1 from the first move
    const startX = e.clientX, start = panes[side], max = maxWidth(panes, side, window.innerWidth, rootPx);
    const move = (ev: PointerEvent) => {
      const dx = ((ev.clientX - startX) * 16) / rootPx;
      const want = side === "left" ? start + dx : start - dx;
      // both widths are stored as drawn, so the other panel's cut width does not scale this one back down
      setLayout((l) => ({ ...l, left: panes.left, right: panes.right, [side]: Math.round(Math.max(MIN_PANEL, Math.min(max, want))) }));
    };
    const up = () => (window.removeEventListener("pointermove", move), window.removeEventListener("pointerup", up));
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const [store, setStore] = useState("inbox");
  const [pickedItem, setPickedItem] = useState<string | null>(opened.get("item"));
  // step i7, "Full screen, Back to list": on a phone the inbox is a list screen and an item screen; a link with ?item=
  // (a push) opens the item screen straight away
  const phone = usePhone();
  const [phoneOpen, setPhoneOpen] = useState(!!opened.get("item"));
  const pickItem = (id: string) => (setPickedItem(id), setPhoneOpen(true), window.scrollTo(0, 0));
  const [push, togglePush, pushError, pushBusy] = usePush();
  const bridges = useBridges();
  // Runs tab box filter (the owner, 2026-12-02, "Box chips + count"); "" is every box
  const [runBox, setRunBox] = useState("");
  const onBox = (r: Run) => !runBox || r.machine === runBox;
  const bridgeSum = summary(bridges.list ?? [], bridges.states);
  // Records (plan bf73af63 F1): loaded only while the Records tab is open
  const [pickedRecord, setPickedRecord] = useState<string | undefined>();
  // Projects (plan 54825b10 s4): its plans, projects and KB counts are read only while the Projects tab is open; the
  // big jobs only while Runs is
  const records = useRecords(tab === "records" || tab === "projects");
  const [pickedProject, setPickedProject] = useState("");
  const projectsData = useProjectsData(tab === "projects");
  // free sessions carry a "no project" chip; a press opens the group "No project" on the Projects page (its fold is
  // set open first, the page then scrolls to it once it is drawn)
  const projectStats = useProjectStats(tab === "sessions" || tab === "runs");
  // every session row shows its project; a session with none carries the move list (the owner, 2026-12-24)
  const sessionProjects = useProjects();
  // a press on a session's project chip: that project alone on the Projects page, its fold open on its sessions
  const openProjectFold = (id: string) => {
    try {
      localStorage.setItem("aad.sections", JSON.stringify({ ...JSON.parse(localStorage.getItem("aad.sections") ?? "{}"), ["projects." + id]: true }));
    } catch { /* a browser with no storage: the project opens by its own header */ }
    setPickedProject(id);
    goTab("projects");
    if (keyNav) closeItems(); // the session popup of a wide screen closes, so the project itself shows
  };
  const sessionMover = useMoveSession(sessionProjects);
  // a run row's project tag (the owner, 2026-12-28: "item in run section got no project tag display"): the same link
  // as the session rows (its session's project, which follows its plan), else its plan's own project for a run with
  // no session yet; a search or a local run never has one, so it carries no tag; undefined: the links are not read
  const runProject = (r: Run) => {
    if (!projectStats?.linked || !sessionProjects || r.action === "search" || r.action === "local") return undefined;
    const id = (r.sessionId && projectStats.linked[r.sessionId]) || plans?.find((p) => p.id === r.planId)?.project || "";
    const p = sessionProjects.find((x) => x.id === id);
    return p ? { id: p.id, name: p.name } : null;
  };
  const openFree = () => {
    try {
      localStorage.setItem("aad.sections", JSON.stringify({ ...JSON.parse(localStorage.getItem("aad.sections") ?? "{}"), [FREE_SECTION]: true }));
    } catch { /* a browser with no storage: the group opens by its own header */ }
    setPickedProject("");
    goTab("projects");
    let tries = 0;
    const find = () => {
      const el = document.querySelector("[data-project-free]") ?? document.querySelector(`[data-section="${FREE_SECTION}"]`);
      if (el) (el as HTMLElement).scrollIntoView({ block: "start" });
      else if (++tries < 20) setTimeout(find, 150);
    };
    setTimeout(find, 150);
  };
  const bigJobs = useBigJobs(tab === "runs");

  // The list filter (the owner, 2026-12-28: "in session and run and all list view where has search feature need to have
  // filter feature too", "like in session I want filter by projects"; his picks "A + C. Filter button and typed", "Build
  // these fields"). A list here holds 10 rows at a time, so while a filter is open or holds a pick the bridge gives every
  // row of the list slim (filterRows.ts); the rows that pass are shown 10 at a time, their whole records read by id.
  const sf = useListFilter("sessions"), rf = useListFilter("runs"), nf = useListFilter("inbox"), pf = useListFilter("plans");
  const wide = winW > STACK_AT; // the lists are in the item popup, whose search box takes the field words (ItemFind)
  const wants = (f: FilterState) => f.active || f.open || !!f.q.trim();
  const sSlim = useFilterRows<SlimSession>("sessions", tab === "sessions" && wants(sf));
  const rSlim = useFilterRows<SlimRun>("runs", tab === "runs" && wants(rf));
  const nSlim = useFilterRows<SlimInbox>("inbox", tab === "inbox" && wants(nf));
  const allPlans = useAllRows<Plan>("plans", (tab === "plans" || tab === "office") && wants(pf));
  const planSettings = useProjectSettings();
  const ofWt = <T extends { workType?: string }>(rows: T[] | null) => (rows && wt !== "all" ? rows.filter((r) => r.workType === wt) : rows);
  const sFields = useMemo(() => sessionFields(namesOf(sessionProjects, []), pins), [sessionProjects, pins]);
  const rFields = useMemo(() => runFields(namesOf(sessionProjects, rSlim.plans)), [sessionProjects, rSlim.plans]);
  const nFields = useMemo(() => inboxFields(namesOf(sessionProjects, nSlim.plans)), [sessionProjects, nSlim.plans]);
  const pFields = useMemo(() => {
    const ids = (sessionProjects ?? []).map((p) => p.id), fallback = defaultOf(planSettings, sessionProjects ?? []);
    return planFields(namesOf(sessionProjects, []), (p) => projectOf(p, ids, fallback));
  }, [sessionProjects, planSettings]);
  const sRows = useMemo(() => ofWt(sSlim.rows), [sSlim.rows, wt]); // eslint-disable-line react-hooks/exhaustive-deps
  const rRows = useMemo(() => rSlim.rows?.filter((r) => RUN_SHOWN.has(r.action) && (!runBox || r.machine === runBox)) ?? null, [rSlim.rows, runBox]);
  const nRows = useMemo(() => ofWt(nSlim.rows), [nSlim.rows, wt]); // eslint-disable-line react-hooks/exhaustive-deps
  const pRows = useMemo(() => (allPlans ? newestFirst(ofWt(allPlans) ?? [], "updatedAt") : null), [allPlans, wt]); // eslint-disable-line react-hooks/exhaustive-deps
  // the plain words of a filter's own box cut the list too (a phone list, the Runs tab); in the item popup the words
  // only rank the rows, as before (ItemFind)
  const sMode = sf.active;
  const rMode = rf.active || wordsOf(rf.q, rFields).length > 0;
  const nMode = nf.active || (!wide && wordsOf(nf.q, nFields).length > 0);
  const pMode = pf.active || (!wide && wordsOf(pf.q, pFields).length > 0);
  const sHits = useHits(sRows, sFields, sf);
  const rHits = useHits(rRows, rFields, rf, slimText);
  const nHits = useHits(nRows, nFields, nf, wide ? undefined : slimText);
  const pHits = useHits(pRows, pFields, pf, wide ? undefined : planText);
  const pageOf = (on: boolean, hits: { id: string }[] | null, f: FilterState) => (on && hits ? hits.slice(0, f.n).map((r) => r.id) : null);
  const sFull = useRowsById<Session>("sessions", pageOf(sMode, sHits, sf), sSlim.stamp);
  const rFull = useRowsById<Run>("commands", pageOf(rMode, rHits, rf), rSlim.stamp);
  const nFull = useRowsById<InboxItem>("inbox", pageOf(nMode, nHits, nf), nSlim.stamp);
  // a row the page already holds live is shown from there, so its state on screen is the state now
  const sShown = sFull.rows.map((s) => (sessions ?? []).find((x) => x.id === s.id) ?? s);
  const rShown = rFull.rows.map((r) => (liveRuns ?? []).find((x) => x.id === r.id) ?? r);
  const nShown = nFull.rows.map((i) => (inbox ?? []).find((x) => x.id === i.id) ?? i);
  const findOf = tab === "sessions" ? { f: sf, take: typedInto(sf, sFields, sRows) } : tab === "inbox" ? { f: nf, take: typedInto(nf, nFields, nRows) }
    : tab === "plans" || tab === "office" ? { f: pf, take: typedInto(pf, pFields, pRows) } : null;

  // Plans, Sessions and Runs list all work; a row that started from Personal carries its green tag (views.ts)
  const shownLive = useMemo(() => (sessions ?? []).filter((s) => wt === "all" || s.workType === wt), [sessions, wt]);
  const shown = sMode ? sShown : shownLive;
  const pinGroups = pinnedFirst(shown, pins);
  // the session in the main view never changes because a filter was ticked: only a press on a row changes it
  const current = shown.find((s) => s.id === picked) ?? shownLive.find((s) => s.id === picked) ?? pinnedFirst(shownLive, pins).pinned[0] ?? shownLive[0] ?? shown[0];
  const liveItems = (inbox ?? []).filter((i) => wt === "all" || i.workType === wt);
  const items = nMode ? [...nShown, ...liveItems.filter((i) => !nShown.some((x) => x.id === i.id))] : liveItems;
  const cancelled = new Set((inbox ?? []).filter(cancelPending).map((i) => i.id)); // their questions close with them
  const waits = (i: InboxItem) => isWaiting(i) && !cancelled.has(i.reviewId ?? "");
  const waiting = (inbox ?? []).filter(waits).length;
  const item = shownItem(items.find((i) => i.id === pickedItem) ?? items.find(waits) ?? items[0], items);
  const shownPlans = pMode && pHits ? pHits.slice(0, pf.n) : (plans ?? []).filter((p) => wt === "all" || p.workType === wt);
  const toShow = planToShow(shownPlans, pickedPlan, readPlan);
  const plan = typeof toShow === "object" ? toShow : undefined;
  // the address holds the open plan's link, so a reload opens the same plan (planName.ts)
  const address = pageAddress(tab, plan, pickedPlan);
  useEffect(() => {
    if (window.location.pathname + window.location.search !== address) window.history.replaceState(null, "", address);
  }, [address]);
  const planInbox = usePlanInbox(plan?.id);
  const planRuns = usePlanRuns(plan?.id);
  const openItem = (id: string) => (pickItem(id), setTab("inbox"));
  const todayUse = usage?.find((u) => u.day === today());
  const month = (usage ?? []).reduce((a, u) => ({ tokens: a.tokens + u.total, cost: a.cost + u.costUsd }), { tokens: 0, cost: 0 });
  const lastSync = (machines ?? []).map((m) => m.syncedAt).sort().at(-1);
  // Work type spend over the same days as the header, so the two always add up.
  const byWorkType = Object.entries(
    (usage ?? []).reduce<Record<string, { total: number; costUsd: number }>>((acc, u) => {
      for (const [w, t] of Object.entries(u.byWorkType)) {
        const a = (acc[w] ??= { total: 0, costUsd: 0 });
        a.total += t.total;
        a.costUsd += t.costUsd;
      }
      return acc;
    }, {}),
  ).sort((a, b) => b[1].costUsd - a[1].costUsd);

  const menuTabs: TabEntry[] = [
    { id: "inbox", label: "Inbox", badge: waiting > 0 && <span className="count">{waiting}</span> },
    { id: "plans", label: "Plans" },
    { id: "sessions", label: "Sessions" },
    { id: "runs", label: "Runs", badge: ((runs ?? []).some((r) => r.status === "running") || atWork.length > 0) && <span className="dot live inline" /> },
    { id: "report", label: "Report", title: "Each run's own numbers: tokens, tool calls, first reply and first chunk time, cost" },
    { id: "projects", label: "Projects", title: "Projects above plans: each with its plans and its own KB records" },
    { id: "records", label: "Records", title: "Records with ids: decisions, attempts, lessons, rules, findings" },
    { id: "office", label: "Office", title: "The 2.5D office town: a tower per project, a floor per plan, a robot per role" },
    ...(["storage"] as const).filter(shownTab).map((id) => ({ id, label: id[0].toUpperCase() + id.slice(1) })),
    { id: "settings", label: "Settings", title: "Font, size, theme and layout: this browser only" },
  ];
  const menuActions: MenuAction[] = [
    { id: "start-session", label: "Start a session", run: () => setStarting("session") },
    { id: "start-plan", label: "Start a plan", run: () => setStarting("plan") },
    { id: "split", label: "Split: Office + work", run: () => split.setMode(toggleSplit(split.mode)) },
    { id: "present", label: "Present", run: () => split.setMode(togglePresent(split.mode)) },
    { id: "fullscreen", label: "Office fullscreen", run: () => split.toggleFull() },
  ];
  // the popup rows (views.ts rowsFor)
  // Q4 (the owner, 2026-12-15, on "Typing 'plan' no longer finds a start action": "bring back two rows"): the + Start row
  // is the two rows Start a session and Start a plan, so "plan" finds Start a plan and "start" finds both
  const startRows = (q: string): MenuRow[] => menuActions.filter((a) => a.id.startsWith("start-") && a.label.toLowerCase().includes(q.trim().toLowerCase()));
  const menuList = (q: string): MenuRow[] => rowsFor(q, settings.hiddenTabs).filter((r) => r.id !== "start").map((r): MenuRow => {
    const t = menuTabs.find((x) => x.id === r.id);
    return { ...r, title: t?.title, badge: t?.badge };
  }).concat(startRows(q))
    .concat(menuActions.filter((a) => !a.id.startsWith("start-") && a.label.toLowerCase().includes(q.trim().toLowerCase()))); // s7 Split and Present
  // codes in the Ctrl + Space box (codes.ts; the owner's idea, 2026-12-21): what a code works on and how it opens things.
  const [codeNote, setCodeNote] = useState<{ text: string; open?: () => void; n: number } | null>(null);
  useEffect(() => {
    if (!codeNote) return;
    const t = setTimeout(() => setCodeNote((c) => (c?.n === codeNote.n ? null : c)), 12000);
    return () => clearTimeout(t);
  }, [codeNote]);
  // G15 (the owner, 2026-12-30: "B. Hand off to backoffice"): setTab leaves Office fullscreen for any other tab, so a tab pick or Ctrl + Space code shows it
  const goTab = (t: TabId) => setTab(t);
  const codeCtx: CodeCtx = {
    inbox: inbox ?? [], waits, sessions: sessions ?? [], runs: runs ?? [],
    current: tab === "sessions" ? current : undefined,
    openSession: (x) => { void openSession(x.id).then((ok) => ok && goTab("sessions")); },
    openPlan: (x) => { setWt("all"); setPickedPlan(x.id); goTab("plans"); },
    openProject: (id) => { setPickedProject(id); goTab("projects"); },
    openItem: (id) => { setWt("all"); pickItem(id); goTab("inbox"); },
    openRuns: () => goTab("runs"),
    openReport: () => goTab("report"),
    note: (text, open) => setCodeNote({ text, open, n: Date.now() }),
  };
  const closeItems = () => { setItemsOpen(false); requestAnimationFrame(() => mainRef.current?.focus({ preventScroll: true })); };
  // a tab pick in the search popup opens that tab's item popup (Runs has no list: the body takes the focus)
  const pickTab = (t: TabId) => {
    setTab(t);
    if (t === "runs" || t === "report") closeItems(); else setItemsOpen(true);
  };

  // the bar keeps one row: when its items do not fit, the middle moves into the ⋯ menu (topFit.ts)
  const [topRef, topTight] = useOneRow<HTMLElement>([topFolded, keyNav, source.source, source.boxes.filter((b) => !b.up).length, source.stuck.length, bridges.list?.length ?? -1].join("|"));

  if (!sessions || !usage || !workTypes || !inbox) return <main className="card">Loading</main>;
  const health = summary(bridges.list ?? [], bridges.states); // which bridges are down or run old code
  // the middle of the top bar: drawn on the bar when it fits, in the ⋯ menu when it does not
  const openWaiting = () => { if (tab === "office" && !phone) split.setMode("split"); setTab("inbox"); };
  const waitCount = waiting;
  const waitLabel = `${waiting} waiting for you`;
  const startLabel = "+ Start";
  const startInOffice: OfficeStart = (kind, project, folder) => { setStartProject(project); setStartFolder(folder); setStartText(""); setStartOffice(true); setStarting(kind); };
  const openStart = () => setStarting(tab === "plans" ? "plan" : "session");
  const boxStats = [
    source.source === "none" && <span className="stat wait-fg" data-boxes="none">{noDataText(bridges.list)}</span>,
    source.source === "off" && (
      <span className="stat wait-fg" data-boxes="off" title="No bridge answers: the page shows no data. It tries again by itself.">
        every bridge is off ({source.boxes.map((b) => b.name || "the bridge").join(", ")}) · no data
      </span>
    ),
    source.source === "on" && source.boxes.some((b) => !b.up) && (
      <span className="stat wait-fg" data-boxes="some" title="This box's bridge does not answer: none of its records are shown until it is back. The page tries again by itself.">
        off: {source.boxes.filter((b) => !b.up).map((b) => b.name || "the bridge").join(", ")}
      </span>
    ),
    source.source === "on" && source.stuck.length > 0 && (
      <span className="stat wait-fg" data-boxes="stuck" title="This box is on but has not answered a read: it is asked again every 5 s; the last data read from it stays.">
        not answering a read: {source.stuck.join(", ")}
      </span>
    ),
  ].filter(Boolean) as JSX.Element[];
  const inboxCard = (i: InboxItem) => (
    <InboxView key={i.id} item={i} session={sessions.find((s) => s.id === i.sessionId)}
      plan={(plans ?? []).find((p) => p.id === i.planId)} onOpenPlan={(id) => (setPickedPlan(id), setTab("plans"))}
      items={inbox} phone={phone} onBack={phone ? () => (setPhoneOpen(false), window.scrollTo(0, 0)) : undefined} />
  );

  return (
    <div className={(phone && tab === "inbox" ? (phoneOpen && item ? "app phone-item" : "app phone-list") : "app") + splitClass(split.mode)}
      style={{ gridTemplateColumns: gridColumns(shownPanes) }}>
      <header ref={topRef} className={"top" + (topFolded ? " folded" : "") + (topTight ? " tight" : "")}>
        {/* the slim bar: where you are, what waits, what is wrong, Start. The rest is in the ⋯ menu (TopMenu.tsx).
            The Personal | Agent governor switch left the bar (the owner, 2026-12-26: "no need of personal/Agent
            governor toggle anymore"), then the Personal view itself ("B. Remove the Personal view"). A bar too narrow for its items keeps the menu button, ⋯ and the right panel
            button; the middle goes into the ⋯ menu (topFit.ts) */}
        {topFolded && <button className="chip fold-top" aria-expanded={false} title="Show the top bar" aria-label="Show the top bar" onClick={() => setTopFolded(false)}>▾</button>}
        {keyNav && (
          <button className="chip menu-btn" aria-haspopup="dialog" title={`Every tab and action (${keyName("search")})`} onClick={() => window.dispatchEvent(new Event(MENU_EVENT))}>
            <span aria-hidden="true">☰</span> Menu: <b>{menuTabs.find((t) => t.id === tab)?.label ?? tab}</b> <kbd>{keyName("search")}</kbd>
          </button>
        )}
        {!topTight && <button className={waitCount ? "pill wait" : "pill"} onClick={openWaiting}>{waitLabel}</button>}
        {!topFolded && !topTight && <>
        {boxStats.map((x, i) => <Fragment key={i}>{x}</Fragment>)}
        {health.down.length > 0 && <HealthPill b={bridges} />}
        <button className="pill start-btn" title={`Start a session or a plan (also ${keyName("search")}, then type start)`} aria-haspopup="dialog"
          onClick={openStart}>
          {startLabel}
        </button>
        </>}
        <button className="chip top-notifications" disabled={!push || push === "unsupported" || push === "home-screen" || push === "no-key" || pushBusy}
          aria-label="Notifications" aria-describedby="push-status" aria-pressed={push === "on"}
          title={pushError ?? (pushBusy ? "Updating notifications" : push === "on" ? "Notifications on - click to turn off" : push === "off" ? "Notifications off - click to turn on" : push ? PUSH_LABEL[push] : "Checking notification status")}
          onClick={togglePush}>
          {push === "on" ? (
            <svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor">
              <path d="M12 22a2 2 0 0 0 2-2h-4a2 2 0 0 0 2 2Zm6-6V11a6 6 0 0 0-5-5.91V4a1 1 0 0 0-2 0v1.09A6 6 0 0 0 6 11v5l-2 2v1h16v-1Z" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" />
              <path d="m3 3 18 18" />
            </svg>
          )}
          {push === "on" && <span className="top-notification-dot" aria-hidden="true" />}
          {push === "denied" && <span className="top-notification-mark" aria-hidden="true">!</span>}
        </button>
        <span id="push-status" className={pushError ? "stat bad push-error" : "sr-only"} role="status" aria-live="polite">
          {pushError ?? (pushBusy ? "Updating notifications" : push === "on" ? "Notifications on" : push === "off" ? "Notifications off" : push === "denied" ? "Notifications blocked by browser settings" : push ? PUSH_LABEL[push] : "Checking notification status")}
        </span>
        <TopMenu alert={health.newCode.length > 0 || (topTight && (waitCount > 0 || boxStats.length > 0))}
          lines={[...(topTight ? boxStats : []),
            <span className="stat">{sessions.filter(isActive).length} active</span>,
            <span className="stat" title="list-price estimate; your plan is a subscription, not this bill">
              today {num(todayUse?.total ?? 0)} tok · {usd(todayUse?.costUsd ?? 0)} est.
            </span>,
            // D5 (the owner, 2026-12-14: "Show once"): with the range at one day it is the same line as today's
            ...(spendDays !== 1 ? [<span className="stat">{usage.length} days {num(month.tokens)} tok · {usd(month.cost)} est.</span>] : []),
            <span className="stat muted">{lastSync ? "synced " + ago(lastSync) : "no sync yet"}</span>,
            <HealthPill b={bridges} />,
          ]}
          items={[
            // the bar's middle, when the bar is too narrow to hold it
            ...(topTight ? [{ id: "waiting", label: waitLabel, run: openWaiting }] : []),
            ...(topTight && !topFolded ? [{ id: "start", label: startLabel, run: openStart }] : []),
            { id: "split", label: split.mode === "off" ? "Split: Office + work" : "Back to one screen", run: () => split.setMode(toggleSplit(split.mode)) },
            { id: "fullscreen", label: "Office fullscreen", title: "Escape leaves", run: () => split.toggleFull() },
            { id: "keys", label: "Keyboard shortcuts", keys: keyName("keys"), run: () => window.dispatchEvent(new Event(SHORTCUTS_EVENT)) },
            { id: "fold", label: topFolded ? "Show the top bar" : "Fold the top bar", run: () => setTopFolded((f) => !f) },
            { id: "signout", label: "Sign out", run: () => void (isLocal() ? localSignOut() : signOut(auth)) },
          ]} />
        {/* the line that confirms where a code went (codes.ts): its own row of the top bar, on the folded strip too */}
        {codeNote && (
          <div className="code-note" role="status" data-code-note>
            <span>{codeNote.text}</span>
            {codeNote.open && <button className="chip" onClick={() => { codeNote.open!(); setCodeNote(null); }}>Open</button>}
            <button className="chip" onClick={() => setCodeNote(null)}>Hide</button>
          </div>
        )}
        {/* the right panel toggle stays on the folded strip too, at its right end (the owner, 2026-12-14: "right panel, not
            left and yes I need the toggle in right side which open the current right panel") */}
        <button className="chip panel-btn pr" title={panes.rightHidden ? (panes.folded.includes("right") ? "Show the right panel (the window is narrow: the left one folds)" : "Show the right panel") : "Hide the right panel"}
          onClick={() => togglePanel("right")}>{panes.rightHidden ? "‹" : "›"}</button>
      </header>
      <StartDialog kind={starting} onKind={setStarting} onClose={() => { setStarting(null); setStartProject(""); setStartFolder(""); setStartText(""); setStartOffice(false); }} project={startProject} folder={startFolder} text={startText} office={startOffice} />

      <TabHold />
      <ShortcutPopup />
      {keyNav && <TabMenu popup tab={openTab} onPick={pickTab} tabs={menuTabs} actions={menuActions} list={menuList} codes={codeCtx} />}
      {keyNav && itemsOpen && <div className="key-pop-back" aria-hidden="true" onMouseDown={closeItems} />}
      <aside className={keyNav ? "side key-pop items-pop" : "side"} hidden={keyNav ? !itemsOpen : panes.leftHidden} tabIndex={-1}
        role={keyNav ? "dialog" : undefined} aria-label={keyNav ? `Pick an item of ${tab}` : undefined}
        onKeyDown={keyNav ? (e) => e.key === "Escape" && (e.preventDefault(), closeItems()) : undefined}
        onBlur={keyNav && itemsOpen ? closeOnLeave(() => setItemsOpen(false)) : undefined}
        onClick={keyNav ? (e) => { const t = e.target as Element; if (t.closest?.(".row:not(.muted)") && (!t.closest("button, a, input, select, textarea") || t.closest("[data-plan-pick]"))) closeItems(); } : undefined}>
        <div className="chips">
          {[{ id: "all", sessions: sessions.length }, ...[...workTypes].sort((a, b) => b.lastAt.localeCompare(a.lastAt))].map((w) => (
            <button key={w.id} className={wt === w.id ? "chip on" : "chip"} onClick={() => setWt(w.id)}>
              {w.id} <span className="muted">{w.sessions}</span>
            </button>
          ))}
        </div>
        {!keyNav && <TabMenu tab={openTab} onPick={setTab} tabs={menuTabs} actions={menuActions} list={menuList} codes={codeCtx} />}
        {keyNav && itemsOpen && <ItemFind tab={tab} onClose={closeItems} q={findOf?.f.q} onQ={findOf ? (t) => findOf.f.setQ(findOf.take(t)) : undefined} />}
        {tab === "settings" ? (
          <SettingsSide onResetLayout={resetLayout} />
        ) : tab === "storage" ? (
          <StorageSide picked={store} onPick={setStore} />
        ) : tab === "projects" ? (
          <ProjectsSide data={projectsData} recs={records} picked={pickedProject} onPick={setPickedProject} />
        ) : tab === "records" ? (
          <RecordsSide rows={records} picked={pickedRecord} onPick={setPickedRecord} />
        ) : tab === "runs" || tab === "report" ? (
          null /* the Report tab has no side list; D1: the Runs panel held only the Start form; the form is the + Start popup now */
        ) : tab === "office" ? (
          <>
            <ListFilter f={pf} fields={pFields} rows={pRows} what="plans" text={keyNav ? undefined : planText} box={!keyNav} q={pf.q} onQ={pf.setQ} />
            <PlanList plans={shownPlans} items={inbox} picked={plan?.id} onPick={setPickedPlan} loading={plans === null || (pMode && !pHits)} />
            {pMode ? <FilterMore f={pf} total={pHits?.length ?? 0} what="plans" /> : <ul className="list"><MoreRow pager={morePlans} what="plans" /></ul>}
          </>
        ) : tab === "plans" ? (
          <>
            <ListFilter f={pf} fields={pFields} rows={pRows} what="plans" text={keyNav ? undefined : planText} box={!keyNav} q={pf.q} onQ={pf.setQ} />
            <PlanList plans={shownPlans} items={inbox} picked={plan?.id} onPick={setPickedPlan} loading={plans === null || (pMode && !pHits)} />
            {pMode ? <FilterMore f={pf} total={pHits?.length ?? 0} what="plans" /> : <ul className="list"><MoreRow pager={morePlans} what="plans" /></ul>}
          </>
        ) : tab === "inbox" ? (
          <>
            <ListFilter f={nf} fields={nFields} rows={nRows} what="inbox items" text={keyNav ? undefined : slimText} box={!keyNav} q={nf.q} onQ={nf.setQ} error={nSlim.error}
              note="a batch of questions is one row" />
            {nMode && !nHits ? <p className="muted small pad">{nSlim.error ? "" : "loading the items that pass the filter"}</p>
              : <InboxList items={nMode ? nShown : items} picked={item?.id} onPick={pickItem} />}
            {nMode ? <FilterMore f={nf} total={nHits?.length ?? 0} what="items" /> : <ul className="list"><MoreRow pager={moreInbox} what="items" /></ul>}
            <div className="pad"><CoordinatorList /></div>
          </>
        ) : (
        <>
        <ListFilter f={sf} fields={sFields} rows={sRows} what="sessions" q={sf.q} onQ={sf.setQ} error={sSlim.error} />
        <div className="pad">
          {keyNav ? <LocalSearch onPick={openSession} /> : <LocalSearch onPick={openSession} q={sf.q} onQ={(t) => sf.setQ(typedInto(sf, sFields, sRows)(t))} />}
        </div>
        {sessionMover.error && <p className="bad small pad" role="alert">{sessionMover.error}</p>}
        <ul className="list">
          {pinGroups.pinned.length > 0 && <li className="muted small pin-head" data-pins={pinGroups.pinned.length}>Pinned ({pinGroups.pinned.length})</li>}
          {[...pinGroups.pinned, ...pinGroups.rest].map((s, i) => (
            <Fragment key={s.id}>
            {i === pinGroups.pinned.length && pinGroups.pinned.length > 0 && <li className="muted small pin-head">Sessions</li>}
            <li className={(s.id === current?.id ? "row on" : "row") + (pins.includes(s.id) ? " pinned" : "")} onClick={() => setPicked(s.id)}>
              <span className={isActive(s) ? "dot live" : "dot"} />
              <div className="grow">
                <div className="title"><PersonalTag x={s} /><SessionChip stats={projectStats} projects={sessionProjects} sessionId={s.id} title={s.title} moved={sessionMover.moved} onMove={sessionMover.move}
                  onOpenProject={openProjectFold} onOpenFree={openFree} />{s.title}</div>
                <div className="muted small">
                  {s.workType} · {ago(s.lastAt)} · {num(s.tokens.total)} tok · {usd(s.tokens.costUsd)}
                </div>
              </div>
              <PinButton on={pins.includes(s.id)} onToggle={() => togglePin(s.id)} />
              <MoreMenu path={`sessions/${s.id}`} />
            </li>
            </Fragment>
          ))}
          {shown.length === 0 && <li className="muted">{sMode ? (sHits ? (sHits.length ? "loading the sessions that pass the filter" : "No session passes the filter.") : sSlim.error ? "" : "loading the sessions that pass the filter") : `No sessions in the last ${RECENT_DAYS} day.`}</li>}
          {sMode ? <li className="more-row"><FilterMore f={sf} total={sHits?.length ?? 0} what="sessions" /></li> : <MoreRow pager={moreSessions} what="sessions" />}
        </ul>
        </>
        )}
      </aside>
      <SplitOffice mode={split.mode} onMode={split.setMode} onFull={split.toggleFull}>
        <OfficeTab plans={plans ?? []} onOpenItem={openItem} onOpenSession={openSessionTab} bridges={bridges} nowOnly full={split.mode === "full"} onStart={startInOffice} />
      </SplitOffice>
      {split.mode === "split" && (
        <SheetBar title={<>{menuTabs.find((t) => t.id === tab)?.label} {menuTabs.find((t) => t.id === tab)?.badge}</>}
          onClose={() => { split.setMode("off"); setTab("office"); }} />
      )}
      <div className="gutter gl" hidden={panes.leftHidden} onPointerDown={drag("left")} title="Drag to resize the left panel" />

      <main className="main" ref={mainRef} tabIndex={-1}>
        {(source.source === "off" || source.source === "none") && tab !== "settings" && (
          <p className="bad" data-no-data>
            {source.source === "none" ? "No bridge is plugged in: there is no data to show, and an empty list here does not mean none exists. Plug one in under Bridge health."
              : `Every bridge is off (${source.boxes.map((b) => b.name || "the bridge").join(", ")}): there is no data to show, and an empty list here does not mean none exists.`}
          </p>
        )}
        <SelectAsk root={mainRef} />
        <BackToTop main={mainRef} />
        {split.mode === "present" ? (
          <PresentWork />
        ) : tab === "settings" ? (
          <SettingsView onResetLayout={resetLayout} />
        ) : tab === "report" ? (
          <ReportView />
        ) : tab === "storage" ? (
          <StorageView name={store} />
        ) : tab === "projects" ? (
          <ProjectsView data={projectsData} recs={records} picked={pickedProject} onPick={setPickedProject}
            onStart={(id) => { setStartProject(id); setStartText(""); setStarting("session"); }}
            onCheck={(p, a) => { setStartProject(p.id); setStartText(checkPrompt(p, a)); setStarting("session"); }}
            onOpenSession={(id) => { void openSession(id).then((ok) => ok && goTab("sessions")); }} />
        ) : tab === "records" ? (
          <RecordsView rows={records} picked={pickedRecord} onPick={setPickedRecord} />
        ) : tab === "runs" ? (
          <>
            {/* what runs comes first; the web search is under the lists. The owner (2026-12-26): "the run setting need to move
                to setting page": the settings of a run are in the Settings tab, group "Runs" */}
            <BoxChips boxes={[...(bridges.list ?? []).map((b) => b.name), ...(machines ?? []).map((m) => m.name)]}
              runs={dedupeRuns([...moreRuns.rows, ...goingRuns])} jobs={jobs ?? []} picked={runBox} onPick={setRunBox} />
            <ListFilter f={rf} fields={rFields} rows={rRows} what="runs" text={slimText} box error={rSlim.error} />
            {rMode ? (
              <>
                {rHits ? <RunList runs={rShown} title={`Runs that pass the filter${runBox ? ` on ${runBox}` : ""} (${rHits.length.toLocaleString("en")})`} projectOf={runProject} onOpenProject={openProjectFold} />
                  : <p className="muted small">{rSlim.error ? "" : "loading the runs that pass the filter"}</p>}
                <FilterMore f={rf} total={rHits?.length ?? 0} what="runs" />
              </>
            ) : (
              <>
                <RunList runs={goingRuns.filter(onBox)} title={runBox ? `Runs going now on ${runBox}` : "Runs going now"} projectOf={runProject} onOpenProject={openProjectFold} />
                <JobList jobs={(jobs ?? []).filter((j) => !runBox || j.machine === runBox || j.targetBox === runBox)} />
                <BigJobList jobs={bigJobs && bigJobs.filter((j) => !runBox || j.machine === runBox)} />
                {moreRuns.rows.length > 0 && <RunList runs={moreRuns.rows.filter((r) => onBox(r) && !goingRuns.some((x) => x.id === r.id))} title={runBox ? `Older runs on ${runBox}` : "Older runs"} projectOf={runProject} onOpenProject={openProjectFold} />}
                <ul className="list"><MoreRow pager={moreRuns} what="runs" auto={false} /></ul>
              </>
            )}
            <SearchBox machines={machines ?? []} runs={runs ?? []} />
            <PlaySessions />
          </>
        ) : tab === "office" ? (
          <OfficeTab plans={plans ?? []} plan={plan ?? undefined} onOpenItem={openItem} onOpenSession={openSessionTab} onPickPlan={setPickedPlan} bridges={bridges} onStart={startInOffice} />
        ) : tab === "plans" ? (
          plan ? (
            <>
              <PlanBoard plans={shownPlans} items={inbox} picked={plan.id} onPick={setPickedPlan} />
              <PlanView key={plan.id} plan={plan} items={newestFirst(dedupe([...(inbox ?? []), ...planInbox]), "createdAt")} session={sessions.find((s) => s.id === plan.sessionId)}
                runs={newestFirst(dedupe([...(runs ?? []), ...planRuns]), "createdAt")} runsRead={isRead(planRuns)} itemsRead={isRead(planInbox)} onOpenItem={openItem} />
            </>
          ) : (
            <>
              {shownPlans.length > 0 && <PlanBoard plans={shownPlans} items={inbox} onPick={setPickedPlan} />}
              <p className="muted" data-plan-shown={String(toShow)}>{toShow === "reading" || !plans ? "Loading" : toShow === "missing" ? "This plan was not found on the bridges that answer." : "No plans in this view."}</p>
              {toShow !== "reading" && toShow !== "missing" && plans && <button className="primary" onClick={() => setStarting("plan")}>Start a plan</button>}
            </>
          )
        ) : tab === "inbox" ? (
          item ? (
            keyNav ? (
              <WaitingCards items={items} shown={item} asked={pickedItem} onPick={pickItem}>{inboxCard(item)}</WaitingCards>
            ) : inboxCard(item)
          ) : (
            <p className="muted">The inbox is empty.</p>
          )
        ) : (
          <>
            {/* step i6: the daily digest sits above the session, where it has the room (on a phone the list panel is
                half the screen) */}
            <DigestView />
            {current ? <SessionView s={current} runs={runs ?? []} pinned={pins.includes(current.id)} onPin={() => togglePin(current.id)} /> : <p className="muted">Pick a session.</p>}
          </>
        )}
      </main>
      <div className="gutter gr" hidden={shownPanes.rightHidden} onPointerDown={drag("right")} title="Drag to resize the right panel" />
      <FileViewer />

      <section className="usage" hidden={shownPanes.rightHidden}>
        <Section id="usage.health" title="Bridge health" extra={`${bridgeSum.on.length} of ${bridgeSum.total} on · each pinged every 20 s`}>
          <HealthPanel b={bridges} jobs={jobs ?? []} />
        </Section>
        <Section id="usage.days" title="Spend by day" extra={spendDays === 1 ? "today" : spendDays ? `last ${spendDays} days` : `${usage.length} days, whole history`}>
          <SpendChart usage={usage} range={spendDays} onRange={setSpendDays} />
        </Section>
        <Section id="usage.check" title="Usage check" extra="Claude plan · Firestore">
          <UsageCheck />
        </Section>
        <Section id="usage.workTypes" title="By work type" extra={spendDays === 1 ? "today" : `${usage.length} days`}>
        <table>
          <tbody>
            {byWorkType.map(([w, t]) => (
              <tr key={w}>
                <td>{w}</td>
                <td className="num">{num(t.total)}</td>
                <td className="num">{usd(t.costUsd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </Section>
      </section>
    </div>
  );
}

function TokenTable({ t }: { t: Tokens }) {
  const rows: [string, number][] = [
    ["Input", t.input],
    ["Output", t.output],
    ["Cache write 5m", t.cacheWrite5m],
    ["Cache write 1h", t.cacheWrite1h],
    ["Cache read", t.cacheRead],
  ];
  return (
    <table>
      <tbody>
        {rows.map(([k, v]) => (
          <tr key={k}>
            <td>{k}</td>
            <td className="num">{nf(v)}</td>
          </tr>
        ))}
        <tr className="sum">
          <td>Total</td>
          <td className="num">
            {nf(t.total)} · {usd(t.costUsd)} est.
          </td>
        </tr>
      </tbody>
    </table>
  );
}

// the pin of a session (pins.ts): on its list row and beside the session's title; a real button, by keys too
function PinButton({ on, onToggle, big }: { on: boolean; onToggle: () => void; big?: boolean }) {
  return (
    <button type="button" className={(big ? "pin-btn big" : "pin-btn") + (on ? " on" : "")} aria-pressed={on}
      title={on ? "Unpin: this session leaves the top of the list" : "Pin: keep this session at the top of the list (this browser)"}
      onClick={(e) => { e.stopPropagation(); onToggle(); }}>{on ? "Unpin" : "Pin"}</button>
  );
}

function SessionView({ s, runs, pinned, onPin }: { s: Session; runs: Run[]; pinned: boolean; onPin: () => void }) {
  return (
    <article data-quote-session={s.id}>
      <h1 className="session-head"><span className="grow">{s.title}</span><PinButton on={pinned} onToggle={onPin} big /></h1>
      {/* the agents still at work in this thread, above the session line (the owner's picks, 2026-12-30: "A. All 3 fixes", "A. Move it above the session line") */}
      <ThreadAgents sessionId={s.id} cwd={s.cwd} />
      {/* the short line; the folder, the start and the prompt count are the first line of the Last prompt fold (the owner, 2026-12-28: "the text in all area I see mostly no need display so first is optimize it"; his pick on the preview: "A. Build all as shown") */}
      <p className="meta" data-session-line>
        <BoxTag name={s.machine} /> {s.workType} · last {ago(s.lastAt)} · {s.messages} replies
        {s.subagents > 0 && <> · {s.subagents} {s.subagents === 1 ? "subagent" : "subagents"}</>} · {Object.keys(s.models).map(shortModel).join(", ")}
      </p>
      <MessageBox key={s.id} s={s} runs={runs} />
      <PlanFromSession s={s} runs={runs} />
      <Section id="session.lastPrompt" title="Last prompt" shut>
        <p className="small muted" data-session-detail>{s.cwd} · started {dt(s.startedAt)} · {s.prompts} prompts · {s.subagents} subagents · {Object.keys(s.models).join(", ")}</p>
        <Md text={s.lastPrompt} cwd={s.cwd} />
      </Section>
      <Section id="session.lastReply" title="Last reply">
        <PcText session={s.id} cwd={s.cwd} />
      </Section>
      <Section id="session.tokens" title="Tokens" extra={`${num(s.tokens.total)} · ${usd(s.tokens.costUsd)} est.`} open={false}>
        <TokenTable t={s.tokens} />
      </Section>
      {s.firstPrompt && s.firstPrompt !== s.title && (
        <Section id="session.firstPrompt" title="First prompt" open={false}>
          <Md text={s.firstPrompt} cwd={s.cwd} />
        </Section>
      )}
    </article>
  );
}

const dedupeRuns = (rs: Run[]) => [...new Map(rs.map((r) => [r.id, r] as const)).values()];
