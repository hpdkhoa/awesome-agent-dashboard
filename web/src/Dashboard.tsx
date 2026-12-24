import { keyName } from "./keyMap";
import { SHORTCUTS_EVENT, ShortcutPopup } from "./ShortcutMap";
import { BoxTag } from "./boxLook";
import { useEffect, useMemo, useRef, useState } from "react";
import { SelectAsk } from "./SelectAsk";
import { QUOTE_EVENT, type QuoteAsk } from "./quote";
import { DEFAULT_LAYOUT, fit, gridColumns, loadLayout, maxWidth, MIN_PANEL, saveLayout, type Layout } from "./layout";
import { SettingsSide, SettingsView } from "./Settings";
import { OfficeTab } from "./OfficeTab";
import { useSettings, type TabId } from "./prefs";
import { signOut } from "firebase/auth";
import { auth, db } from "./firebase";
import { isLocal, localSignOut } from "./local";
import { RECENT_DAYS, isRead, newestFirst, useInbox, useJobs, useLeft, useMachines, usePager, usePlanInbox, usePlan, usePlanRuns, usePlans, planToShow, useProjects, useRuns, useSessions, useUsage, useWorkTypes, type InboxItem, type Pager, type Plan, type Run, type Session, type Tokens } from "./data";
import { PlaySessions } from "./PlaySessions";
import { BoxChips, JobList, MessageBox, ModeSwitch, PlanFromSession, RunList, SearchBox } from "./Runs";
import { StartDialog, type StartKind } from "./StartDialog";
import { HomeNeeds, HomeSide, PersonalHome } from "./PersonalHome";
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
import { closeOnLeave, cursorKey, focusBehind, isItemKey, isViewKey, loneAlt, moveCursor, otherPopupOpen, pageKey, pageTop, screenBox } from "./keyNav";
import { firstTab as viewFirstTab, inView, isPersonal, loadView, otherView, rowsFor, saveView, viewOf, type View } from "./views";
import { PersonalTag, ViewSwitch } from "./ViewSwitch";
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
import { SessionChip, useMoveSession } from "./SessionProject";
import { BigJobList } from "./BigJobs";
import { FREE_SECTION, useBigJobs, useProjectStats } from "./projectData";
import { InboxList, InboxView, cancelPending, isWaiting, shownItem } from "./Inbox";
import { WaitingCards } from "./WaitingCards";
import { usePhone } from "./phone";
import { useEntries, useFx, useGold } from "./moneyData";
import { EntryForm, MoneyView } from "./Money";
import { RatesReport, RatesSide } from "./Rates";
import { StorageSide, StorageView } from "./Storage";
import { dt, nf, ago } from "./fmt";
import { BackToTop } from "./BackToTop";
import { CoordinatorList } from "./Coordinator";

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
// scroll, Ctrl + Down or the Down mark reaching the last row). It loads again only after it left the screen and came back,
// so a short or searched list never chains reads; there the row is a button (Tab then Enter, or a press).
function MoreRow<T>({ pager, what }: { pager: Pager<T>; what: string }) {
  const at = useRef<HTMLLIElement>(null);
  const now = useRef(pager);
  now.current = pager; // the observer calls the pager of the last draw (its more() reads after the last page read)
  useEffect(() => {
    const el = at.current;
    if (!el || pager.done || !el.closest(".items-pop")) return;
    const seen = new IntersectionObserver(([e]) => {
      const p = now.current;
      if (e.isIntersecting && !p.loading && !p.done && el.checkVisibility?.()) p.more();
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, [pager.done]);
  // The owner (2026-12-24): "do as infinite scroll effect which hold the view and only load more below". The view stays
  // at the list end after a page, so a page that added only a few rows leaves this row on screen and the observer does
  // not fire again: the next page is read here, until the row is pushed under the screen or no older row is left. Only
  // in a list longer than its box (a short list never chains reads) and only after a page that came (never on an error).
  useEffect(() => {
    const el = at.current;
    const pop = el?.closest<HTMLElement>(".items-pop");
    if (!el || !pop || !pager.pages || pager.loading || pager.done || !el.checkVisibility?.()) return;
    const r = el.getBoundingClientRect(), b = pop.getBoundingClientRect();
    if (pop.scrollHeight > pop.clientHeight + 1 && r.top < b.bottom && r.bottom > b.top) pager.more();
  }, [pager.pages]);
  if (pager.done) return <li className="muted small">{pager.pages ? `no older ${what}` : ""}</li>;
  return (
    <li ref={at} className="more-row">
      <button className="load-more-btn" disabled={pager.loading} onClick={pager.more}>
        {pager.loading ? "loading" : `Load 10 more ${what}`}
      </button>
    </li>
  );
}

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
  const source = useSource(); // which bridges answer now (fs.ts)
  const [startProject, setStartProject] = useState(""); // Start here on the Projects page: the project the form starts on
  const [starting, setStarting] = useState<StartKind | null>(null); // D1: the Start popup, open on session or plan
  const [spendDays, setSpendDays] = useState(1); // the spend range: today by default (the owner's words, 2026-11-13)
  const usage = useUsage(spendDays);
  const workTypes = useWorkTypes();
  const machines = useMachines();
  const liveInbox = useInbox();
  useLeft(moreInbox, liveInbox, "inbox");
  const inbox = liveInbox ? newestFirst(dedupe([...liveInbox, ...moreInbox.rows]), "createdAt") : null;
  const liveRuns = useRuns();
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
  // two views (dec:732, dec:740): the last view of this browser; a link opens its own tab, in the view that lists it
  const linkTab: TabId | null = opened.get("run") ? "runs" : opened.get("plan") ? "plans" : opened.get("item") ? "inbox" : null;
  // Q12 (the owner, 2026-12-15: "yes"): with Home as this browser's start tab the page opens on Personal Home
  const [view, setView] = useState<View>(() => (linkTab ? viewOf(linkTab, loadView()) : settings.startTab === "home" ? "personal" : loadView()));
  const personal = view === "personal";
  const [openTab, setTab] = useState<TabId>(linkTab ?? viewFirstTab(view, settings.startTab));
  const switchView = (v: View, to?: TabId) => { setView(v); saveView(v); setTab((t) => to ?? (viewOf(t, v) === v ? t : viewFirstTab(v, settings.startTab))); };
  // the Office's free sessions (walkers, the hall, ships, comets) open their session in the Sessions tab
  const openSessionTab = (id: string) => { void openSession(id).then((ok) => { if (ok) setTab("sessions"); }); };
  // s7 (Split.tsx): in Split and Present the body shows the work tab; with Office open that is the last other tab
  const split = useSplit(openTab);
  const tab = split.tab;
  // local mode (local.ts): Money and Rates live on Firestore and the price routes, so they are not offered
  const shownTab = (t: TabId) => !settings.hiddenTabs.includes(t) && !(isLocal() && (t === "money" || t === "rates"));
  useEffect(() => { if (!shownTab(tab)) setTab(viewFirstTab(view, settings.startTab)); }, [settings.hiddenTabs]);
  // s6 (dec:738): Ctrl + Shift + Space switches the view, anywhere
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (isViewKey(e)) { e.preventDefault(); switchView(otherView(view)); } };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  });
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
  // s4 (dec:741): Personal has no right panel; the body takes its width
  const shownPanes = { ...panes, ...(keyNav ? { leftHidden: true } : {}), ...(personal ? { rightHidden: true } : {}) };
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
  const [push, turnOnPush] = usePush();
  const bridges = useBridges();
  // Runs tab box filter (the owner, 2026-12-02, "Box chips + count"); "" is every box
  const [runBox, setRunBox] = useState("");
  const onBox = (r: Run) => !runBox || r.machine === runBox;
  const bridgeSum = summary(bridges.list ?? [], bridges.states);
  // Money data loads only while the Money or Rates tab is open.
  const entries = useEntries(tab === "money");
  // Records (plan bf73af63 F1): loaded only while the Records tab is open
  const [pickedRecord, setPickedRecord] = useState<string | undefined>();
  // Projects (plan 54825b10 s4): its plans, projects and KB counts are read only while the Projects tab is open; the
  // big jobs only while Runs is
  const records = useRecords(tab === "records" || tab === "projects");
  const [pickedProject, setPickedProject] = useState("");
  const projectsData = useProjectsData(tab === "projects");
  // free sessions carry a "no project" chip; a press opens the group "No project" on the Projects page (its fold is
  // set open first, the page then scrolls to it once it is drawn)
  const projectStats = useProjectStats(tab === "sessions");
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
  const fx = useFx(tab === "money" || tab === "rates");
  const gold = useGold(tab === "money" || tab === "rates");

  // Plans, Sessions and Runs: Personal lists only personal work, Agent governor all of it (views.ts inView)
  const shown = useMemo(() => inView(view, sessions ?? []).filter((s) => wt === "all" || s.workType === wt), [sessions, wt, view]);
  const current = shown.find((s) => s.id === picked) ?? shown[0];
  const items = (inbox ?? []).filter((i) => wt === "all" || i.workType === wt);
  const cancelled = new Set((inbox ?? []).filter(cancelPending).map((i) => i.id)); // their questions close with them
  const waits = (i: InboxItem) => isWaiting(i) && !cancelled.has(i.reviewId ?? "");
  const waiting = (inbox ?? []).filter(waits).length;
  const item = shownItem(items.find((i) => i.id === pickedItem) ?? items.find(waits) ?? items[0], items);
  const shownPlans = inView(view, plans ?? []).filter((p) => wt === "all" || p.workType === wt);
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

  // Personal header (dec:741): what waits for the owner and what runs, personal work only
  const [homeNeeds, setHomeNeeds] = useState(0); // HomeNeeds, drawn in Personal only
  const needsYou = personal ? homeNeeds : (inbox ?? []).filter((i) => waits(i) && isPersonal(i)).length;
  const myRunning = inView("personal", runs ?? []).filter((r) => r.status === "running").length;
  const menuTabs: TabEntry[] = [
    { id: "home", label: "Home", badge: needsYou > 0 && <span className="count">{needsYou}</span> },
    { id: "inbox", label: "Inbox", badge: waiting > 0 && <span className="count">{waiting}</span> },
    { id: "plans", label: "Plans" },
    { id: "sessions", label: "Sessions" },
    { id: "runs", label: "Runs", badge: inView(view, runs ?? []).some((r) => r.status === "running") && <span className="dot live inline" /> },
    { id: "report", label: "Report", title: "Each run's own numbers: tokens, tool calls, first reply and first chunk time, cost" },
    { id: "projects", label: "Projects", title: "Projects above plans: each with its plans and its own KB records" },
    { id: "records", label: "Records", title: "Records with ids: decisions, attempts, lessons, rules, findings" },
    { id: "office", label: "Office", title: "The 2.5D office town: a tower per project, a floor per plan, a robot per role" },
    ...(["money", "rates", "storage"] as const).filter(shownTab).map((id) => ({ id, label: id[0].toUpperCase() + id.slice(1) })),
    { id: "settings", label: "Settings", title: "Font, size, theme and layout: this browser only" },
  ];
  const menuActions: MenuAction[] = [
    { id: "start-session", label: "Start a session", run: () => setStarting("session") },
    { id: "start-plan", label: "Start a plan", run: () => setStarting("plan") },
    { id: "split", label: "Split: Office + work", run: () => split.setMode(toggleSplit(split.mode)) },
    { id: "present", label: "Present", run: () => split.setMode(togglePresent(split.mode)) },
    { id: "fullscreen", label: "Office fullscreen", run: () => split.toggleFull() },
  ];
  // the popup rows of this view (views.ts rowsFor): the switch row on top, the other view's tabs only when typed, marked
  // Q4 (the owner, 2026-12-15, on "Typing 'plan' no longer finds a start action": "bring back two rows"): Agent governor's
  // + Start row is the two rows Start a session and Start a plan again, so "plan" finds Start a plan and "start" finds both
  const startRows = (q: string): MenuRow[] => menuActions.filter((a) => a.id.startsWith("start-") && a.label.toLowerCase().includes(q.trim().toLowerCase()));
  const menuList = (q: string): MenuRow[] => rowsFor(view, q, settings.hiddenTabs).filter((r) => r.id !== "start").map((r): MenuRow => {
    if (r.id === "switch") return { ...r, run: () => switchView(otherView(view)) };
    if (r.id === "new-task") return { ...r, run: () => setStarting("session") }; // the bridge marks it personal (s5)
    const t = menuTabs.find((x) => x.id === r.id);
    return { ...r, title: r.mark ? `Enter switches to ${r.mark} and opens ${r.label}` : t?.title, badge: t?.badge };
  }).concat(personal ? [] : startRows(q))
    .concat(menuActions.filter((a) => !a.id.startsWith("start-") && a.label.toLowerCase().includes(q.trim().toLowerCase()))); // s7 Split and Present, both views
  // codes in the Ctrl + Space box (codes.ts; the owner's idea, 2026-12-21): what a code works on and how it opens things.
  // A thing of the other view switches the view first, as a tab found by search does (dec:738).
  const [codeNote, setCodeNote] = useState<{ text: string; open?: () => void; n: number } | null>(null);
  useEffect(() => {
    if (!codeNote) return;
    const t = setTimeout(() => setCodeNote((c) => (c?.n === codeNote.n ? null : c)), 12000);
    return () => clearTimeout(t);
  }, [codeNote]);
  const goTab = (t: TabId, v: View = viewOf(t, view)) => (v !== view ? switchView(v, t) : setTab(t));
  const codeCtx: CodeCtx = {
    view, inbox: inbox ?? [], waits, sessions: sessions ?? [], runs: runs ?? [],
    current: tab === "sessions" ? current : undefined,
    switchView: () => switchView(otherView(view)),
    openSession: (x) => { void openSession(x.id).then((ok) => ok && goTab("sessions", isPersonal(x) ? "personal" : "agent")); },
    openPlan: (x) => { setWt("all"); setPickedPlan(x.id); goTab("plans", isPersonal(x) ? "personal" : "agent"); },
    openProject: (id) => { setPickedProject(id); goTab("projects"); },
    openItem: (id) => { setWt("all"); pickItem(id); goTab("inbox"); },
    openRuns: () => goTab("runs"),
    openReport: () => goTab("report"),
    note: (text, open) => setCodeNote({ text, open, n: Date.now() }),
  };
  const closeItems = () => { setItemsOpen(false); requestAnimationFrame(() => mainRef.current?.focus({ preventScroll: true })); };
  // a tab pick in the search popup opens that tab's item popup (Runs has no list: the body takes the focus)
  // a tab of the other view (found by search) switches the view first (dec:738: "Enter switches")
  const pickTab = (t: TabId) => {
    if (viewOf(t, view) !== view) switchView(otherView(view), t); else setTab(t);
    if (t === "runs" || t === "report" || t === "home") closeItems(); else setItemsOpen(true);
  };

  if (!sessions || !usage || !workTypes || !inbox) return <main className="card">Loading</main>;
  const health = summary(bridges.list ?? [], bridges.states); // which bridges are down or run old code
  const inboxCard = (i: InboxItem) => (
    <InboxView key={i.id} item={i} session={sessions.find((s) => s.id === i.sessionId)}
      plan={(plans ?? []).find((p) => p.id === i.planId)} onOpenPlan={(id) => (setPickedPlan(id), setTab("plans"))}
      items={inbox} phone={phone} onBack={phone ? () => (setPhoneOpen(false), window.scrollTo(0, 0)) : undefined} />
  );

  return (
    <div className={(phone && tab === "inbox" ? (phoneOpen && item ? "app phone-item" : "app phone-list") : "app") + splitClass(split.mode)}
      style={{ gridTemplateColumns: gridColumns(shownPanes) }}>
      <header className={topFolded ? "top folded" : "top"}>
        {/* the slim bar: where you are, what waits, what is wrong, Start. The rest is in the ⋯ menu (TopMenu.tsx) */}
        {topFolded && <button className="chip fold-top" aria-expanded={false} title="Show the top bar" aria-label="Show the top bar" onClick={() => setTopFolded(false)}>▾</button>}
        {keyNav && (
          <button className="chip menu-btn" aria-haspopup="dialog" title={`Every tab and action (${keyName("search")})`} onClick={() => window.dispatchEvent(new Event(MENU_EVENT))}>
            <span aria-hidden="true">☰</span> <b>{menuTabs.find((t) => t.id === tab)?.label ?? "Menu"}</b> <kbd>{keyName("search")}</kbd>
          </button>
        )}
        {/* s3 (dec:732): the view switch takes the title's place; it stays on the folded top (dec:741) */}
        <ViewSwitch view={view} onView={(v) => v !== view && switchView(v)} />
        {personal ? (
          <button className={needsYou ? "pill wait" : "pill"} onClick={() => setTab("home")}>{needsYou} need you</button>
        ) : (
          <button className={waiting ? "pill wait" : "pill"} onClick={() => { if (tab === "office" && !phone) split.setMode("split"); setTab("inbox"); }}>
            {waiting} waiting for you
          </button>
        )}
        {!topFolded && <>
        {source.source === "none" && <span className="stat wait-fg" data-boxes="none">{noDataText(bridges.list)}</span>}
        {source.source === "off" && (
          <span className="stat wait-fg" data-boxes="off" title="No bridge answers: the page shows no data. It tries again by itself.">
            every bridge is off ({source.boxes.map((b) => b.name || "the bridge").join(", ")}) · no data
          </span>
        )}
        {source.source === "on" && source.boxes.some((b) => !b.up) && (
          <span className="stat wait-fg" data-boxes="some" title="This box's bridge does not answer: none of its records are shown until it is back. The page tries again by itself.">
            off: {source.boxes.filter((b) => !b.up).map((b) => b.name || "the bridge").join(", ")}
          </span>
        )}
        {source.source === "on" && source.stuck.length > 0 && (
          <span className="stat wait-fg" data-boxes="stuck" title="This box is on but has not answered a read: it is asked again every 5 s; the last data read from it stays.">
            not answering a read: {source.stuck.join(", ")}
          </span>
        )}
        {!personal && health.down.length > 0 && <HealthPill b={bridges} />}
        <button className="pill start-btn" title={personal ? `Start a personal task (also ${keyName("search")}, then type new)` : `Start a session or a plan (also ${keyName("search")}, then type start)`} aria-haspopup="dialog"
          onClick={() => setStarting(!personal && tab === "plans" ? "plan" : "session")}>
          {personal ? "+ New task" : "+ Start"}
        </button>
        </>}
        <TopMenu alert={!personal && (health.newCode.length > 0 || push === "off")}
          lines={personal ? [
            <span className="stat">{myRunning} running</span>,
            <span className="stat muted">{lastSync ? "synced " + ago(lastSync) : "no sync yet"}</span>,
          ] : [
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
            { id: "split", label: split.mode === "off" ? "Split: Office + work" : "Back to one screen", run: () => split.setMode(toggleSplit(split.mode)) },
            { id: "fullscreen", label: "Office fullscreen", title: "Escape leaves", run: () => split.toggleFull() },
            ...(push && !personal ? [{ id: "push", label: PUSH_LABEL[push], disabled: push !== "off", title: "A push when a run needs your approval and when a run ends", run: turnOnPush }] : []),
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
        {!personal && <button className="chip panel-btn pr" title={panes.rightHidden ? (panes.folded.includes("right") ? "Show the right panel (the window is narrow: the left one folds)" : "Show the right panel") : "Hide the right panel"}
          onClick={() => togglePanel("right")}>{panes.rightHidden ? "‹" : "›"}</button>}
      </header>
      {personal && <HomeNeeds onCount={setHomeNeeds} />}
      <StartDialog kind={starting} onKind={setStarting} onClose={() => { setStarting(null); setStartProject(""); }} personal={personal} project={startProject} />

      <TabHold />
      <ShortcutPopup />
      {keyNav && <TabMenu popup tab={openTab} onPick={pickTab} tabs={menuTabs} actions={menuActions} list={menuList} codes={codeCtx} />}
      {keyNav && itemsOpen && <div className="key-pop-back" aria-hidden="true" onMouseDown={closeItems} />}
      <aside className={keyNav ? "side key-pop items-pop" : "side"} hidden={keyNav ? !itemsOpen : panes.leftHidden} tabIndex={-1}
        role={keyNav ? "dialog" : undefined} aria-label={keyNav ? `Pick an item of ${tab}` : undefined}
        onKeyDown={keyNav ? (e) => e.key === "Escape" && (e.preventDefault(), closeItems()) : undefined}
        onBlur={keyNav && itemsOpen ? closeOnLeave(() => setItemsOpen(false)) : undefined}
        onClick={keyNav ? (e) => { const t = e.target as Element; if (t.closest?.(".row:not(.muted)") && (!t.closest("button, a, input, select, textarea") || t.closest("[data-plan-pick]"))) closeItems(); } : undefined}>
{tab !== "home" && (
                <div className="chips">
          {[{ id: "all", sessions: sessions.length }, ...[...workTypes].sort((a, b) => b.lastAt.localeCompare(a.lastAt))].map((w) => (
            <button key={w.id} className={wt === w.id ? "chip on" : "chip"} onClick={() => setWt(w.id)}>
              {w.id} <span className="muted">{w.sessions}</span>
            </button>
          ))}
        </div>)}
        {!keyNav && <TabMenu tab={openTab} onPick={(t) => (viewOf(t, view) !== view ? switchView(otherView(view), t) : setTab(t))} tabs={menuTabs.filter((t) => viewOf(t.id, view) === view)} actions={menuActions} list={menuList} codes={codeCtx} />}
        {keyNav && itemsOpen && <ItemFind tab={tab} onClose={closeItems} />}
        {tab === "settings" ? (
          <SettingsSide onResetLayout={resetLayout} />
        ) : tab === "storage" ? (
          <StorageSide picked={store} onPick={setStore} />
        ) : tab === "projects" ? (
          <ProjectsSide data={projectsData} recs={records} picked={pickedProject} onPick={setPickedProject} />
        ) : tab === "records" ? (
          <RecordsSide rows={records} picked={pickedRecord} onPick={setPickedRecord} />
        ) : tab === "money" ? (
          <EntryForm fx={fx} gold={gold} />
        ) : tab === "rates" ? (
          <RatesSide fx={fx} gold={gold} />
        ) : tab === "home" ? (
          keyNav ? <HomeSide /> : null /* Q10: the Ctrl + Backspace popup lists the tasks; a phone has them on Home itself */
        ) : tab === "runs" || tab === "report" ? (
          null /* the Report tab has no side list; D1: the Runs panel held only the Start form; the form is the + Start popup now */
        ) : tab === "office" ? (
          <>
            <PlanList plans={shownPlans} items={inbox} picked={plan?.id} onPick={setPickedPlan} loading={plans === null} />
            <ul className="list"><MoreRow pager={morePlans} what="plans" /></ul>
          </>
        ) : tab === "plans" ? (
          <>
            <PlanList plans={shownPlans} items={inbox} picked={plan?.id} onPick={setPickedPlan} loading={plans === null} />
            <ul className="list"><MoreRow pager={morePlans} what="plans" /></ul>
          </>
        ) : tab === "inbox" ? (
          <>
            <InboxList items={items} picked={item?.id} onPick={pickItem} />
            <ul className="list"><MoreRow pager={moreInbox} what="items" /></ul>
            <div className="pad"><CoordinatorList /></div>
          </>
        ) : (
        <>
        <div className="pad">
          <LocalSearch onPick={openSession} />
        </div>
        {sessionMover.error && <p className="bad small pad" role="alert">{sessionMover.error}</p>}
        <ul className="list">
          {shown.map((s) => (
            <li key={s.id} className={s.id === current?.id ? "row on" : "row"} onClick={() => setPicked(s.id)}>
              <span className={isActive(s) ? "dot live" : "dot"} />
              <div className="grow">
                <div className="title"><PersonalTag x={s} /><SessionChip stats={projectStats} projects={sessionProjects} sessionId={s.id} title={s.title} moved={sessionMover.moved} onMove={sessionMover.move}
                  onOpenProject={openProjectFold} onOpenFree={openFree} />{s.title}</div>
                <div className="muted small">
                  {s.workType} · {ago(s.lastAt)} · {num(s.tokens.total)} tok · {usd(s.tokens.costUsd)}
                </div>
              </div>
              <MoreMenu path={`sessions/${s.id}`} />
            </li>
          ))}
          {shown.length === 0 && <li className="muted">No sessions in the last {RECENT_DAYS} day.</li>}
          <MoreRow pager={moreSessions} what="sessions" />
        </ul>
        </>
        )}
      </aside>
      <SplitOffice mode={split.mode} onMode={split.setMode} onFull={split.toggleFull}>
        <OfficeTab plans={plans ?? []} onOpenItem={openItem} onOpenSession={openSessionTab} bridges={bridges} nowOnly />
      </SplitOffice>
      {split.mode === "split" && (
        <SheetBar title={<>{menuTabs.find((t) => t.id === tab)?.label} {menuTabs.find((t) => t.id === tab)?.badge}</>}
          onClose={() => { split.setMode("off"); if (!personal) setTab("office"); }} />
      )}
      <div className="gutter gl" hidden={panes.leftHidden} onPointerDown={drag("left")} title="Drag to resize the left panel" />

      <main className="main" ref={mainRef} tabIndex={-1}>
        {(source.source === "off" || source.source === "none") && tab !== "money" && tab !== "rates" && tab !== "settings" && (
          <p className="bad" data-no-data>
            {source.source === "none" ? "No bridge is plugged in: there is no data to show, and an empty list here does not mean none exists. Plug one in under Bridge health."
              : `Every bridge is off (${source.boxes.map((b) => b.name || "the bridge").join(", ")}): there is no data to show, and an empty list here does not mean none exists.`}
          </p>
        )}
        <SelectAsk root={mainRef} />
        <BackToTop main={mainRef} />
        {split.mode === "present" ? (
          <PresentWork />
        ) : tab === "home" ? (
          <section data-home>
            <PersonalHome />
          </section>
        ) : tab === "settings" ? (
          <SettingsView onResetLayout={resetLayout} />
        ) : tab === "report" ? (
          <ReportView />
        ) : tab === "storage" ? (
          <StorageView name={store} />
        ) : tab === "projects" ? (
          <ProjectsView data={projectsData} recs={records} picked={pickedProject} onPick={setPickedProject}
            onStart={(id) => { setStartProject(id); setStarting("session"); }}
            onOpenSession={(id) => { void openSession(id).then((ok) => ok && goTab("sessions")); }} />
        ) : tab === "records" ? (
          <RecordsView rows={records} picked={pickedRecord} onPick={setPickedRecord} />
        ) : tab === "money" ? (
          entries && fx && gold ? <MoneyView entries={entries} fx={fx} gold={gold} /> : <p className="muted">Loading</p>
        ) : tab === "rates" ? (
          fx && gold ? <RatesReport fx={fx} gold={gold} /> : <p className="muted">Loading</p>
        ) : tab === "runs" ? (
          <>
            {/* what runs comes first; the web search and the settings of a run are under the lists */}
            <BoxChips boxes={[...(bridges.list ?? []).map((b) => b.name), ...(machines ?? []).map((m) => m.name)]}
              runs={dedupeRuns([...(liveRuns ?? []), ...moreRuns.rows])} jobs={jobs ?? []} picked={runBox} onPick={setRunBox} />
            <RunList runs={inView(view, liveRuns ?? []).filter(onBox)} title={runBox ? `Runs going now on ${runBox}` : "Runs going now"} />
            <JobList jobs={inView(view, jobs ?? []).filter((j) => !runBox || j.machine === runBox || j.targetBox === runBox)} />
            <BigJobList jobs={bigJobs && bigJobs.filter((j) => !runBox || j.machine === runBox)} />
            {moreRuns.rows.length > 0 && <RunList runs={inView(view, moreRuns.rows).filter((r) => onBox(r) && !(liveRuns ?? []).some((x) => x.id === r.id))} title={runBox ? `Older runs on ${runBox}` : "Older runs"} />}
            <ul className="list"><MoreRow pager={moreRuns} what="runs" /></ul>
            <SearchBox machines={machines ?? []} runs={runs ?? []} />
            <ModeSwitch />
            <PlaySessions />
          </>
        ) : tab === "office" ? (
          <OfficeTab plans={plans ?? []} plan={plan ?? undefined} onOpenItem={openItem} onOpenSession={openSessionTab} onPickPlan={setPickedPlan} bridges={bridges} />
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
            {current ? <SessionView s={current} runs={runs ?? []} /> : <p className="muted">Pick a session.</p>}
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

function SessionView({ s, runs }: { s: Session; runs: Run[] }) {
  return (
    <article data-quote-session={s.id}>
      <h1>{s.title}</h1>
      <p className="meta">
        {s.workType} · <BoxTag name={s.machine} /> · {s.cwd}
        <br />
        started {dt(s.startedAt)} · last {ago(s.lastAt)} · {s.prompts} prompts · {s.messages} replies ·{" "}
        {s.subagents} subagents · {Object.keys(s.models).join(", ")}
      </p>
      <MessageBox key={s.id} s={s} runs={runs} />
      <PlanFromSession s={s} runs={runs} />
      <Section id="session.lastPrompt" title="Last prompt">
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
