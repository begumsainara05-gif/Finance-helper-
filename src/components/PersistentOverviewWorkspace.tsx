import { useEffect, useMemo, useState, type ReactNode } from "react";
import { financeApi, type ApiClient, type ApiRun, type ApiSession } from "../api/financeApi";
import { DEFAULT_PRACTICE_MONTH, PRACTICE_MONTHS, reportingMonthKey } from "../utils/practiceMonths";
import { loadClientDirectory } from "../utils/loadClientDirectory";

import { Activity, AlertCircle, ArrowRight, BriefcaseBusiness, ClipboardList, FileSpreadsheet, LoaderCircle, PlusCircle, RefreshCw } from "lucide-react";

type Section = "Overview" | "Clients" | "Reconciliation" | "Exceptions" | "Reports" | "Team";
type RunSummary = {
  id: string; client_id: string; rules_version: string; status: string;
  result_count: number; created_at: string; completed_at: string | null;
};
type OpenCase = {
  id: string; client_id: string; client_name: string; reconciliation_run_id: string;
  case_key: string; status: "open" | "in_review" | "resolved" | "dismissed"; created_at: string;
};
function dateLabel(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" }).format(date);
}
function statusLabel(value: string): string {
  return value.replaceAll("_", " ").replace(/\b\w/g, letter => letter.toUpperCase());
}

const PAGE_SIZE = 100;
const MAX_HISTORY_ITEMS = 10_100;

async function loadAllPages<T>(
  fetchPage: (offset: number) => Promise<{ items: T[]; total_count: number }>
): Promise<{ items: T[]; totalCount: number; truncated: boolean }> {
  const first = await fetchPage(0);
  const items = [...first.items];
  const totalCount = Number.isFinite(first.total_count) ? first.total_count : items.length;
  const target = Math.min(totalCount, MAX_HISTORY_ITEMS);
  const offsets = first.items.length < PAGE_SIZE ? [] : Array.from(
    { length: Math.ceil(Math.max(0, target - items.length) / PAGE_SIZE) },
    (_, index) => items.length + (index * PAGE_SIZE)
  );
  for (let index = 0; index < offsets.length; index += 5) {
    const pages = await Promise.all(offsets.slice(index, index + 5).map(fetchPage));
    for (const page of pages) {
      items.push(...page.items);
      if (page.items.length < PAGE_SIZE) break;
    }
    if (pages.some(page => page.items.length < PAGE_SIZE)) break;
  }
  return { items, totalCount, truncated: totalCount > items.length && items.length >= MAX_HISTORY_ITEMS };
}

export function PersistentOverviewWorkspace({ session, onNavigate, selectedMonth = DEFAULT_PRACTICE_MONTH, onMonthChange = () => {} }: {
  session: ApiSession;
  onNavigate: (section: Section) => void;
  selectedMonth?: string;
  onMonthChange?: (month: string) => void;
}) {
  const [clients, setClients] = useState<ApiClient[]>([]);
  const [clientTotal, setClientTotal] = useState<number | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [openCases, setOpenCases] = useState<OpenCase[]>([]);
  const [latestDetail, setLatestDetail] = useState<ApiRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [errors, setErrors] = useState<string[]>([]);
  const [historyTruncated, setHistoryTruncated] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setErrors([]);
    setClients([]);
    setClientTotal(null);
    setRuns([]);
    setOpenCases([]);
    setLatestDetail(null);
    setHistoryTruncated(false);
    void Promise.allSettled([
      loadClientDirectory(session),
      financeApi.listClients(session, { limit: 1, offset: 0, status: "active" }),
      loadAllPages(offset => financeApi.listRuns(session, undefined, { limit: PAGE_SIZE, offset })),
      loadAllPages(offset => financeApi.listExceptions(session, { status: "open", limit: PAGE_SIZE, offset }))
    ]).then(([clientDirectoryResult, activeClientCountResult, runResult, caseResult]) => {
      if (!active) return;
      const nextErrors: string[] = [];
      let truncated = false;
      if (clientDirectoryResult.status === "fulfilled") {
        setClients(clientDirectoryResult.value.items);
        truncated ||= clientDirectoryResult.value.truncated;
      } else nextErrors.push(clientDirectoryResult.reason instanceof Error ? clientDirectoryResult.reason.message : "Client names are unavailable.");
      if (activeClientCountResult.status === "fulfilled") {
        setClientTotal(activeClientCountResult.value.total_count);
      } else nextErrors.push(activeClientCountResult.reason instanceof Error ? activeClientCountResult.reason.message : "Active client total is unavailable.");
      if (runResult.status === "fulfilled") {
        setRuns(runResult.value.items);
        truncated ||= runResult.value.truncated;
      } else nextErrors.push(runResult.reason instanceof Error ? runResult.reason.message : "Saved runs are unavailable.");
      if (caseResult.status === "fulfilled") {
        setOpenCases(caseResult.value.items);
        truncated ||= caseResult.value.truncated;
      } else nextErrors.push(caseResult.reason instanceof Error ? caseResult.reason.message : "Open exception cases are unavailable for this role.");
      if (active) {
        setErrors(nextErrors);
        setHistoryTruncated(truncated);
      }
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [session.accessToken, session.organizationId, refreshKey]);

  const clientNames = useMemo(() => new Map(clients.map(client => [client.id, client.display_name])), [clients]);
  const monthRuns = useMemo(() => runs.filter(run => reportingMonthKey(run.created_at) === selectedMonth), [runs, selectedMonth]);
  const monthOpenCases = useMemo(() => openCases.filter(item => reportingMonthKey(item.created_at) === selectedMonth), [openCases, selectedMonth]);
  const latestRun = monthRuns[0];

  useEffect(() => {
    let active = true;
    setLatestDetail(null);
    if (!latestRun) return () => { active = false; };
    void financeApi.getRun(session, latestRun.id, 0).then(detail => {
      if (active) setLatestDetail(detail);
    }).catch(caught => {
      if (active) setErrors(current => [...current, caught instanceof Error ? caught.message : "Latest run detail is unavailable."]);
    });
    return () => { active = false; };
  }, [session.accessToken, session.organizationId, latestRun?.id]);

  const exactCount = latestDetail?.category_counts.exact ?? latestDetail?.category_counts.exact_match ?? null;
  const reviewCount = latestDetail && exactCount !== null ? Math.max(0, latestDetail.result_count - exactCount) : null;
  const metric = (label: string, value: string, note: string, icon: ReactNode, destination: Section) =>
    <button className="stat-card stat-card-action" type="button" onClick={() => onNavigate(destination)} aria-label={`${label}: ${value}. ${note}`}>
      <div className="stat-top"><span>{label}</span><div className="stat-icon blue">{icon}</div></div>
      <div className="stat-value">{value}</div><div className="stat-note">{note}</div>
    </button>;
  const refresh = () => setRefreshKey(value => value + 1);

  return <div className="workflow-page persistent-overview">
    <div className="section-heading">
      <div><h2>Practice overview</h2><p>Live, organization-scoped operational snapshot</p></div>
      <label className="period-control" htmlFor="practice-overview-month"><span>Reporting month</span><select id="practice-overview-month" className="period-select" aria-label="Practice overview month" value={selectedMonth} onChange={event => onMonthChange(event.target.value)}>{PRACTICE_MONTHS.map(month => <option key={month.value} value={month.value}>{month.label}</option>)}</select></label>
      <button className="text-action overview-refresh" type="button" onClick={refresh} disabled={loading} aria-label="Refresh overview">
        <RefreshCw size={14} className={loading ? "spin-icon" : ""}/>{loading ? "Refreshing…" : "Refresh"}
      </button>
    </div>
    {errors.map((error, index) => <div className="import-error overview-error" role="alert" key={index}>
      <AlertCircle size={15}/><span>{error}</span><button type="button" onClick={refresh} disabled={loading}>Retry</button>
    </div>)}
    {loading && <div className="muted-cell report-loading" role="status"><LoaderCircle className="spin-icon" size={15}/> Loading saved workspace data…</div>}
    <div className="stats-grid">
      {metric("Active clients", clientTotal === null ? "—" : clientTotal.toLocaleString("en-IN"), "Server-reported organization total · View clients", <BriefcaseBusiness size={18}/>, "Clients")}
      {metric("Reconciliation runs · selected month", loading && runs.length === 0 ? "—" : monthRuns.length.toLocaleString("en-IN"), "All available saved runs · View reports", <FileSpreadsheet size={18}/>, "Reports")}
      {metric("Exact matches · latest run", exactCount === null ? "—" : exactCount.toLocaleString("en-IN"), latestRun ? "From the latest saved run · View report" : "No saved run available · View reports", <FileSpreadsheet size={18}/>, "Reports")}
      {metric("Open cases · selected month", loading && openCases.length === 0 ? "—" : monthOpenCases.length.toLocaleString("en-IN"), "All available open cases · Review exceptions", <Activity size={18}/>, "Exceptions")}
    </div>

    <section className="panel overview-actions-panel">
      <div className="panel-heading"><div><h3>Quick actions</h3><p>Jump directly into your practice workflows</p></div><span className="demo-tag-inline">WORKSPACE</span></div>
      <div className="overview-action-grid">
        <button type="button" className="overview-action" onClick={() => onNavigate("Clients")}><span className="overview-action-icon"><BriefcaseBusiness size={18}/></span><span><strong>Manage clients</strong><small>Open client workspaces</small></span><ArrowRight size={16}/></button>
        <button type="button" className="overview-action" onClick={() => onNavigate("Reconciliation")}><span className="overview-action-icon"><PlusCircle size={18}/></span><span><strong>New reconciliation</strong><small>Validate and compare files</small></span><ArrowRight size={16}/></button>
        <button type="button" className="overview-action" onClick={() => onNavigate("Exceptions")}><span className="overview-action-icon"><ClipboardList size={18}/></span><span><strong>Review exceptions</strong><small>Work through open cases</small></span><ArrowRight size={16}/></button>
        <button type="button" className="overview-action" onClick={() => onNavigate("Reports")}><span className="overview-action-icon"><FileSpreadsheet size={18}/></span><span><strong>Practice reports</strong><small>Inspect saved workpapers</small></span><ArrowRight size={16}/></button>
      </div>
    </section>

    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Latest reconciliation</h3><p>Most recent saved run in {PRACTICE_MONTHS.find(month => month.value === selectedMonth)?.label || selectedMonth}</p></div><span className="demo-tag-inline">SERVER DATA</span></div>
      {!loading && !latestRun && <div className="report-empty"><FileSpreadsheet size={22}/><strong>No saved reconciliation runs</strong><span>Complete a supported reconciliation to populate this overview.</span><button type="button" className="button button-secondary" onClick={() => onNavigate("Reconciliation")}>Start a reconciliation <ArrowRight size={14}/></button></div>}
      {latestRun && <div className="report-metrics">
        <div className="report-metric"><span>Client</span><strong>{clientNames.get(latestRun.client_id) || "Client not in first 100 active clients"}</strong><small>Client ID {latestRun.client_id.slice(0, 8)}…</small></div>
        <div className="report-metric"><span>Run status</span><strong><span className={`overview-run-status ${latestRun.status.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`}>{statusLabel(latestRun.status)}</span></strong><small>{dateLabel(latestRun.created_at)}</small></div>
        <div className="report-metric"><span>Classifications</span><strong>{latestRun.result_count.toLocaleString("en-IN")}</strong><small>{latestRun.rules_version}</small></div>
        <div className="report-metric"><span>Needs review</span><strong>{reviewCount === null ? "—" : reviewCount.toLocaleString("en-IN")}</strong><small>Non-exact classifications in this run</small></div>
      </div>}
      {latestRun && <div className="overview-detail-actions"><button type="button" className="text-action" onClick={() => onNavigate("Reports")}>Open saved report <ArrowRight size={14}/></button></div>}
    </section>

    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Recent saved runs</h3><p>Most recent organization-visible reconciliation history</p></div><span className="demo-tag-inline">{monthRuns.length} IN MONTH</span></div>
      {monthRuns.length > 0 ? <div className="table-wrap"><table><thead><tr><th>CLIENT</th><th>CREATED</th><th>STATUS</th><th>CLASSIFICATIONS</th><th>RULES</th></tr></thead><tbody>{monthRuns.slice(0, 5).map(run => <tr key={run.id}><td>{clientNames.get(run.client_id) || "Client unavailable"}</td><td>{dateLabel(run.created_at)}</td><td><span className={`overview-run-status ${run.status.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`}>{statusLabel(run.status)}</span></td><td>{run.result_count.toLocaleString("en-IN")}</td><td>{run.rules_version}</td></tr>)}</tbody></table></div> : !loading && <p className="settings-preview-note">No saved runs were found for this reporting month in the available history.</p>}
      <div className="overview-footer-row"><p className="settings-preview-note">Run and open-case counts are filtered by reporting month using paginated organization records. Active client total is organization-wide, not month-filtered. Development-only synthetic-data integration.</p><button type="button" className="text-action" onClick={() => onNavigate("Reports")}>View reports <ArrowRight size={14}/></button></div>
      {historyTruncated && <p className="settings-preview-note" role="status">This organization has more than 10,100 records in at least one history list. The overview is capped at 10,100 items for responsiveness; use Reports and Exceptions to browse individual records within their supported paging limits.</p>}
    </section>
  </div>;
}
