import { useEffect, useMemo, useState, type ReactNode } from "react";
import { financeApi, type ApiClient, type ApiRun, type ApiSession } from "../api/financeApi";
import { Activity, AlertCircle, BriefcaseBusiness, FileSpreadsheet, LoaderCircle, RefreshCw } from "lucide-react";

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

export function PersistentOverviewWorkspace({ session }: { session: ApiSession }) {
  const [clients, setClients] = useState<ApiClient[]>([]);
  const [clientTotal, setClientTotal] = useState<number | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [openCases, setOpenCases] = useState<OpenCase[]>([]);
  const [latestDetail, setLatestDetail] = useState<ApiRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [errors, setErrors] = useState<string[]>([]);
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
    void Promise.allSettled([
      financeApi.listClients(session, { limit: 100, offset: 0, status: "active" }),
      financeApi.listRuns(session),
      financeApi.listExceptions(session, { status: "open", limit: 100, offset: 0 })
    ]).then(async ([clientResult, runResult, caseResult]) => {
      if (!active) return;
      const nextErrors: string[] = [];
      if (clientResult.status === "fulfilled") {
        setClients(clientResult.value.items);
        setClientTotal(clientResult.value.total_count);
      } else nextErrors.push(clientResult.reason instanceof Error ? clientResult.reason.message : "Client metrics are unavailable.");
      if (runResult.status === "fulfilled") {
        setRuns(runResult.value.items);
        const latest = runResult.value.items[0];
        if (latest) {
          try {
            const detail = await financeApi.getRun(session, latest.id, 0);
            if (active) setLatestDetail(detail);
          } catch (caught) {
            if (active) nextErrors.push(caught instanceof Error ? caught.message : "Latest run detail is unavailable.");
          }
        }
      } else nextErrors.push(runResult.reason instanceof Error ? runResult.reason.message : "Saved runs are unavailable.");
      if (caseResult.status === "fulfilled") setOpenCases(caseResult.value.items);
      else nextErrors.push(caseResult.reason instanceof Error ? caseResult.reason.message : "Open exception cases are unavailable for this role.");
      if (active) setErrors(nextErrors);
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [session.accessToken, session.organizationId, refreshKey]);

  const clientNames = useMemo(() => new Map(clients.map(client => [client.id, client.display_name])), [clients]);
  const latestRun = runs[0];
  const exactCount = latestDetail?.category_counts.exact ?? latestDetail?.category_counts.exact_match ?? null;
  const reviewCount = latestDetail && exactCount !== null ? Math.max(0, latestDetail.result_count - exactCount) : null;
  const metric = (label: string, value: string, note: string, icon: ReactNode) =>
    <div className="stat-card"><div className="stat-top"><span>{label}</span><div className="stat-icon blue">{icon}</div></div><div className="stat-value">{value}</div><div className="stat-note">{note}</div></div>;

  return <div className="workflow-page persistent-overview">
    <div className="section-heading"><div><h2>Practice overview</h2><p>Live, organization-scoped operational snapshot</p></div><button className="text-action" type="button" onClick={() => setRefreshKey(value => value + 1)} disabled={loading}><RefreshCw size={14}/> Refresh</button></div>
    {errors.map((error, index) => <div className="import-error" role="alert" key={index}><AlertCircle size={15}/>{error}</div>)}
    {loading && <div className="muted-cell report-loading"><LoaderCircle className="spin-icon" size={15}/> Loading saved workspace data…</div>}
    <div className="stats-grid">
      {metric("Active clients", clientTotal === null ? "—" : clientTotal.toLocaleString("en-IN"), "Server-reported organization total", <BriefcaseBusiness size={18}/>)}
      {metric("Saved reconciliation runs", runs.length.toLocaleString("en-IN"), "Latest 100 runs loaded", <FileSpreadsheet size={18}/>)}
      {metric("Exact matches · latest run", exactCount === null ? "—" : exactCount.toLocaleString("en-IN"), latestRun ? "From the latest saved run" : "No saved run available", <FileSpreadsheet size={18}/>)}
      {metric("Open cases loaded", openCases.length === 100 ? "100+" : openCases.length.toLocaleString("en-IN"), "First 100 open cases; not a global total", <Activity size={18}/>)}
    </div>
    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Latest reconciliation</h3><p>Most recent saved run visible to this organization</p></div><span className="demo-tag-inline">SERVER DATA</span></div>
      {!loading && !latestRun && <div className="report-empty"><FileSpreadsheet size={22}/><strong>No saved reconciliation runs</strong><span>Complete a supported reconciliation to populate this overview.</span></div>}
      {latestRun && <div className="report-metrics">
        <div className="report-metric"><span>Client</span><strong>{clientNames.get(latestRun.client_id) || "Client not in first 100 active clients"}</strong><small>Client ID {latestRun.client_id.slice(0, 8)}…</small></div>
        <div className="report-metric"><span>Run status</span><strong>{latestRun.status}</strong><small>{dateLabel(latestRun.created_at)}</small></div>
        <div className="report-metric"><span>Classifications</span><strong>{latestRun.result_count.toLocaleString("en-IN")}</strong><small>{latestRun.rules_version}</small></div>
        <div className="report-metric"><span>Needs review</span><strong>{reviewCount === null ? "—" : reviewCount.toLocaleString("en-IN")}</strong><small>Non-exact classifications in this run</small></div>
      </div>}
    </section>
    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Recent saved runs</h3><p>Most recent organization-visible reconciliation history</p></div><span className="demo-tag-inline">{runs.length} LOADED</span></div>
      {runs.length > 0 ? <div className="table-wrap"><table><thead><tr><th>CLIENT</th><th>CREATED</th><th>STATUS</th><th>CLASSIFICATIONS</th><th>RULES</th></tr></thead><tbody>{runs.slice(0, 5).map(run => <tr key={run.id}><td>{clientNames.get(run.client_id) || "Client unavailable"}</td><td>{dateLabel(run.created_at)}</td><td>{run.status}</td><td>{run.result_count.toLocaleString("en-IN")}</td><td>{run.rules_version}</td></tr>)}</tbody></table></div> : !loading && <p className="settings-preview-note">No recent saved runs to display.</p>}
      <p className="settings-preview-note">Metrics are based on server responses for the selected organization. Open cases are capped at 100 in this view; no unsupported organization-wide exception total is inferred. This remains a development-only synthetic-data integration.</p>
    </section>
  </div>;
}
