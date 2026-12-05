import { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import { SelectAsk } from "./SelectAsk";
import { QUOTE_EVENT, type QuoteAsk } from "./quote";
import { DEFAULT_LAYOUT, clampWidth, gridColumns, loadLayout, saveLayout, type Layout } from "./layout";
import { useSettings, type TabId } from "./prefs";
import { signOut } from "firebase/auth";
import { auth } from "./firebase";
import { RECENT_DAYS, isRead, newestFirst, useInbox, useJobs, useLeft, useMachines, usePager, usePlanInbox, usePlan, usePlanRuns, usePlans, planToShow, useRuns, useSessions, useUsage, useWorkTypes, type InboxItem, type Pager, type Plan, type Run, type Session, type Tokens } from "./data";
import { PlaySessions } from "./PlaySessions";
import { BoxChips, JobList, MessageBox, ModeSwitch, PlanFromSession, RunList, SearchBox, StartForm } from "./Runs";
import { usePush, type PushState } from "./notify";
import { FileViewer, PcText } from "./FileView";
import { SpendChart } from "./Charts";
import { useSource } from "./fs";
import { UsageCheck } from "./UsageCheck";
import { summary } from "./bridgeHealth";
import { HealthPanel, HealthPill, useBridges } from "./Health";
import { MoreMenu } from "./MoreMenu";
import { pageAddress } from "./planName";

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
import { InboxList, InboxView, cancelPending, isWaiting, shownItem } from "./Inbox";
import { usePhone } from "./phone";
import { useEntries, useFx, useGold } from "./moneyData";
import { dt, nf, ago } from "./fmt";
import { BackToTop } from "./BackToTop";
import { CoordinatorList } from "./Coordinator";

const ACTIVE_MS = 5 * 60 * 1000;

// Tabs that load when first opened (the page split, 2026-12-05): each is its own file, so the first paint does not wait
// for the plan views, Money, Rates, Storage or Settings. Inbox, Sessions and Runs stay in the dashboard's own file:
// every tab uses parts of them.
const plans = () => import("./Plans");
const PlanBoard = lazy(() => plans().then((m) => ({ default: m.PlanBoard })));
const PlanList = lazy(() => plans().then((m) => ({ default: m.PlanList })));
const PlanView = lazy(() => plans().then((m) => ({ default: m.PlanView })));
const EntryForm = lazy(() => import("./Money").then((m) => ({ default: m.EntryForm })));
const MoneyView = lazy(() => import("./Money").then((m) => ({ default: m.MoneyView })));
const RatesSide = lazy(() => import("./Rates").then((m) => ({ default: m.RatesSide })));
const RatesReport = lazy(() => import("./Rates").then((m) => ({ default: m.RatesReport })));
const StorageSide = lazy(() => import("./Storage").then((m) => ({ default: m.StorageSide })));
const StorageView = lazy(() => import("./Storage").then((m) => ({ default: m.StorageView })));
const SettingsSide = lazy(() => import("./Settings").then((m) => ({ default: m.SettingsSide })));
const SettingsView = lazy(() => import("./Settings").then((m) => ({ default: m.SettingsView })));
const TabLoading = <p className="muted pad" data-tab-loading>Loading</p>;

export const num = (n: number) =>
  n >= 1e9 ? (n / 1e9).toFixed(2) + "B" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n);
export const usd = (n: number) => "$" + nf(n, { maximumFractionDigits: n < 10 ? 2 : 0 });


const isActive = (s: Session) => Date.now() - Date.parse(s.lastAt) < ACTIVE_MS;
const today = () => new Date().toLocaleDateString("en-CA");
const dedupe = <T extends { id: string }>(rows: T[]) => rows.filter((r, i) => rows.findIndex((x) => x.id === r.id) === i);

// Show more: the next 10 older rows, one read each, never a listener (the owner's words, 2026-11-13).
function MoreRow<T>({ pager, what }: { pager: Pager<T>; what: string }) {
  if (pager.done) return <li className="muted small">{pager.pages ? `no older ${what}` : ""}</li>;
  return (
    <li className="row muted small" onClick={pager.more}>
      {pager.loading ? "loading" : `Show more ${what} (10 older, 10 reads)`}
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
  const sessions = liveSessions ? newestFirst(dedupe([...liveSessions, ...moreSessions.rows]), "lastAt") : null;
  const source = useSource(); // which bridges answer now (fs.ts)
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
  const [tab, setTab] = useState<TabId>(opened.get("run") ? "runs" : opened.get("plan") ? "plans" : opened.get("item") ? "inbox" : settings.startTab);
  const shownTab = (t: TabId) => !settings.hiddenTabs.includes(t);
  useEffect(() => { if (!shownTab(tab)) setTab("inbox"); }, [settings.hiddenTabs]);
  // "Ask about this" on words of a plan, a session or a run (SelectAsk.tsx): open the plan or the session whose message
  // box takes the quote, if it is not on screen (the owner's words, 2026-11-10: "when in sessions and run then the cite
  // will direct to the message box")
  const mainRef = useRef<HTMLElement>(null);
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
  const drag = (side: "left" | "right") => (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX, start = layout[side];
    const move = (ev: PointerEvent) => {
      const dx = ev.clientX - startX;
      setLayout((l) => ({ ...l, [side]: clampWidth(side === "left" ? start + dx : start - dx, window.innerWidth) }));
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
  const records = useRecords(tab === "records");
  const fx = useFx(tab === "money" || tab === "rates");
  const gold = useGold(tab === "money" || tab === "rates");

  const shown = useMemo(() => (sessions ?? []).filter((s) => wt === "all" || s.workType === wt), [sessions, wt]);
  const current = shown.find((s) => s.id === picked) ?? shown[0];
  const items = (inbox ?? []).filter((i) => wt === "all" || i.workType === wt);
  const cancelled = new Set((inbox ?? []).filter(cancelPending).map((i) => i.id)); // their questions close with them
  const waits = (i: InboxItem) => isWaiting(i) && !cancelled.has(i.reviewId ?? "");
  const waiting = (inbox ?? []).filter(waits).length;
  const item = shownItem(items.find((i) => i.id === pickedItem) ?? items.find(waits) ?? items[0], items);
  const shownPlans = (plans ?? []).filter((p) => wt === "all" || p.workType === wt);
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

  if (!sessions || !usage || !workTypes || !inbox) return <main className="card">Loading</main>;

  return (
    <div className={phone && tab === "inbox" ? (phoneOpen && item ? "app phone-item" : "app phone-list") : "app"}
      style={{ gridTemplateColumns: gridColumns(layout) }}>
      <header className="top">
        <button className="chip panel-btn" title={layout.leftHidden ? "Show the left panel" : "Hide the left panel"}
          onClick={() => setLayout((l) => ({ ...l, leftHidden: !l.leftHidden }))}>{layout.leftHidden ? "›" : "‹"}</button>
        <strong>Agent dashboard</strong>
        {source.source === "none" && <span className="stat wait-fg" data-boxes="none">no bridge plugged in · no data</span>}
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
        <button className={waiting ? "pill wait" : "pill"} onClick={() => setTab("inbox")}>
          {waiting} waiting for you
        </button>
        <span className="stat">
          {sessions.filter(isActive).length} active
        </span>
        <span className="stat" title="list-price estimate; your plan is a subscription, not this bill">
          today {num(todayUse?.total ?? 0)} tok · {usd(todayUse?.costUsd ?? 0)} est.
        </span>
        <span className="stat">
          {spendDays === 1 ? "today" : `${usage.length} days`} {num(month.tokens)} tok · {usd(month.cost)} est.
        </span>
        <span className="stat muted">{lastSync ? "synced " + ago(lastSync) : "no sync yet"}</span>
        <HealthPill b={bridges} />
        {push && (
          <button className={push === "off" ? "pill wait" : "pill"} disabled={push !== "off"} onClick={turnOnPush}
            title="A push when a run needs your approval and when a run ends">
            {PUSH_LABEL[push]}
          </button>
        )}
        <button className="right" onClick={() => signOut(auth)}>
          Sign out
        </button>
        <button className="chip panel-btn" title={layout.rightHidden ? "Show the right panel" : "Hide the right panel"}
          onClick={() => setLayout((l) => ({ ...l, rightHidden: !l.rightHidden }))}>{layout.rightHidden ? "‹" : "›"}</button>
      </header>

      <aside className="side" hidden={layout.leftHidden}>
        <div className="chips">
          {[{ id: "all", sessions: sessions.length }, ...[...workTypes].sort((a, b) => b.lastAt.localeCompare(a.lastAt))].map((w) => (
            <button key={w.id} className={wt === w.id ? "chip on" : "chip"} onClick={() => setWt(w.id)}>
              {w.id} <span className="muted">{w.sessions}</span>
            </button>
          ))}
        </div>
        <div className="tabs">
          <button className={tab === "inbox" ? "tab on" : "tab"} onClick={() => setTab("inbox")}>
            Inbox {waiting > 0 && <span className="count">{waiting}</span>}
          </button>
          <button className={tab === "plans" ? "tab on" : "tab"} onClick={() => setTab("plans")}>
            Plans
          </button>
          <button className={tab === "sessions" ? "tab on" : "tab"} onClick={() => setTab("sessions")}>
            Sessions
          </button>
          <button className={tab === "runs" ? "tab on" : "tab"} onClick={() => setTab("runs")}>
            Runs {(runs ?? []).some((r) => r.status === "running") && <span className="dot live inline" />}
          </button>
          <button className={tab === "records" ? "tab on" : "tab"} onClick={() => setTab("records")} title="Records with ids: decisions, attempts, lessons, rules, findings">
            Records
          </button>
          {shownTab("money") && (
          <button className={tab === "money" ? "tab on" : "tab"} onClick={() => setTab("money")}>
            Money
          </button>
          )}
          {shownTab("rates") && (
          <button className={tab === "rates" ? "tab on" : "tab"} onClick={() => setTab("rates")}>
            Rates
          </button>
          )}
          {shownTab("storage") && (
          <button className={tab === "storage" ? "tab on" : "tab"} onClick={() => setTab("storage")}>
            Storage
          </button>
          )}
          <button className={tab === "settings" ? "tab on" : "tab"} onClick={() => setTab("settings")} title="Font, size, theme and layout: this browser only">
            Settings
          </button>
        </div>
        <Suspense fallback={TabLoading}>
        {tab === "settings" ? (
          <SettingsSide onResetLayout={resetLayout} />
        ) : tab === "storage" ? (
          <StorageSide picked={store} onPick={setStore} />
        ) : tab === "records" ? (
          <RecordsSide rows={records} picked={pickedRecord} onPick={setPickedRecord} />
        ) : tab === "money" ? (
          <EntryForm fx={fx} gold={gold} />
        ) : tab === "rates" ? (
          <RatesSide fx={fx} gold={gold} />
        ) : tab === "runs" ? (
          <div className="pad">
            <StartForm machines={machines ?? []} />
          </div>
        ) : tab === "plans" ? (
          <>
            <div className="pad">
              <StartForm machines={machines ?? []} plan />
            </div>
            <PlanList plans={shownPlans} items={inbox} picked={plan?.id} onPick={setPickedPlan} />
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
          <LocalSearch onPick={setPicked} known={new Set(sessions.map((s) => s.id))} />
        </div>
        <ul className="list">
          {shown.map((s) => (
            <li key={s.id} className={s.id === current?.id ? "row on" : "row"} onClick={() => setPicked(s.id)}>
              <span className={isActive(s) ? "dot live" : "dot"} />
              <div className="grow">
                <div className="title">{s.title}</div>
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
        </Suspense>
      </aside>
      <div className="gutter gl" hidden={layout.leftHidden} onPointerDown={drag("left")} title="Drag to resize the left panel" />

      <main className="main" ref={mainRef}>
        {(source.source === "off" || source.source === "none") && tab !== "money" && tab !== "rates" && tab !== "settings" && (
          <p className="bad" data-no-data>
            {source.source === "none" ? "No bridge is plugged in: there is no data to show, and an empty list here does not mean none exists. Plug one in under Bridge health."
              : `Every bridge is off (${source.boxes.map((b) => b.name || "the bridge").join(", ")}): there is no data to show, and an empty list here does not mean none exists.`}
          </p>
        )}
        <SelectAsk root={mainRef} />
        <BackToTop main={mainRef} />
        <Suspense fallback={TabLoading}>
        {tab === "settings" ? (
          <SettingsView onResetLayout={resetLayout} />
        ) : tab === "storage" ? (
          <StorageView name={store} />
        ) : tab === "records" ? (
          <RecordsView rows={records} picked={pickedRecord} onPick={setPickedRecord} />
        ) : tab === "money" ? (
          entries && fx && gold ? <MoneyView entries={entries} fx={fx} gold={gold} /> : <p className="muted">Loading</p>
        ) : tab === "rates" ? (
          fx && gold ? <RatesReport fx={fx} gold={gold} /> : <p className="muted">Loading</p>
        ) : tab === "runs" ? (
          <>
            <SearchBox machines={machines ?? []} runs={runs ?? []} />
            <ModeSwitch />
            <BoxChips boxes={[...(bridges.list ?? []).map((b) => b.name), ...(machines ?? []).map((m) => m.name)]}
              runs={dedupeRuns([...(liveRuns ?? []), ...moreRuns.rows])} jobs={jobs ?? []} picked={runBox} onPick={setRunBox} />
            <RunList runs={(liveRuns ?? []).filter(onBox)} title={runBox ? `Runs going now on ${runBox}` : "Runs going now"} />
            <JobList jobs={(jobs ?? []).filter((j) => !runBox || j.machine === runBox || j.targetBox === runBox)} />
            <PlaySessions />
            {moreRuns.rows.length > 0 && <RunList runs={moreRuns.rows.filter((r) => onBox(r) && !(liveRuns ?? []).some((x) => x.id === r.id))} title={runBox ? `Older runs on ${runBox}` : "Older runs"} />}
            <ul className="list"><MoreRow pager={moreRuns} what="runs" /></ul>
          </>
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
              <p className="muted" data-plan-shown={String(toShow)}>{toShow === "reading" || !plans ? "Loading" : toShow === "missing" ? "This plan was not found on the bridges that answer." : "No plans yet."}</p>
            </>
          )
        ) : tab === "inbox" ? (
          item ? (
            <InboxView key={item.id} item={item} session={sessions.find((s) => s.id === item.sessionId)}
              plan={(plans ?? []).find((p) => p.id === item.planId)} onOpenPlan={(id) => (setPickedPlan(id), setTab("plans"))}
              items={inbox} phone={phone} onBack={phone ? () => (setPhoneOpen(false), window.scrollTo(0, 0)) : undefined} />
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
        </Suspense>
      </main>
      <div className="gutter gr" hidden={layout.rightHidden} onPointerDown={drag("right")} title="Drag to resize the right panel" />
      <FileViewer />

      <section className="usage" hidden={layout.rightHidden}>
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
        {s.workType} · {s.machine} · {s.cwd}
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
