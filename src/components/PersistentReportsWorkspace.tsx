import { useEffect, useMemo, useRef, useState } from "react";
import { financeApi, type ApiAuditEvent, type ApiClient, type ApiRun, type ApiSession } from "../api/financeApi";
import { downloadCsvFile, escapeCsvCell } from "../utils/downloadCsv";
import { loadClientDirectory } from "../utils/loadClientDirectory";
import { Activity, AlertCircle, ChevronLeft, ChevronRight, ClipboardList, Download, FileSpreadsheet, LoaderCircle, RefreshCw, ShieldCheck } from "lucide-react";

const MAX_RUN_OFFSET = 10_000;

type RunSummary = {
  id: string; client_id: string; rules_version: string; status: string;
  result_count: number; created_at: string; completed_at: string | null;
};

function dateLabel(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium", timeStyle: "short"
  }).format(date);
}

function exportRun(run: ApiRun, summary: RunSummary, clientName: string) {
  const rows = [
    ["Finance Helper persisted reconciliation workpaper"],
    ["Client", clientName],
    ["Run ID", summary.id],
    ["Rules version", run.rules_version],
    ["Run status", run.status],
    ["Created at", dateLabel(summary.created_at)],
    ["Total classifications", run.result_count],
    [],
    ["Classification", "Supplier GSTIN", "Document type", "Invoice number", "GSTR-2B source rows", "Purchase source rows", "Differences", "Explanation"],
    ...run.matches.map(match => {
      const detail = match.difference_summary;
      return [
        match.classification,
        detail.match_key.supplier_gstin,
        detail.match_key.document_type,
        detail.match_key.invoice_number,
        detail.gstr2b_source_rows.join("; "),
        detail.purchase_source_rows.join("; "),
        detail.differences.map(item => item.field + ": GSTR-2B=" + item.gstr2b_value + "; Purchase=" + item.purchase_value).join(" | "),
        detail.explanation
      ];
    })
  ];
  const csv = rows.map(row => row.map(escapeCsvCell).join(",")).join("\r\n");
  downloadCsvFile(["\uFEFF", csv], `finance-helper-run-${summary.id.slice(0, 8)}.csv`);
}

export function PersistentReportsWorkspace({ session }: { session: ApiSession }) {
  const [clients, setClients] = useState<ApiClient[]>([]);
  const [clientsTruncated, setClientsTruncated] = useState(false);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [runTotalCount, setRunTotalCount] = useState(0);
  const [nextRunOffset, setNextRunOffset] = useState(0);
  const [loadingMoreRuns, setLoadingMoreRuns] = useState(false);
  const [events, setEvents] = useState<ApiAuditEvent[]>([]);
  const [selectedRun, setSelectedRun] = useState<RunSummary | null>(null);
  const [runDetail, setRunDetail] = useState<ApiRun | null>(null);
  const [matchOffset, setMatchOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [runError, setRunError] = useState("");
  const [auditError, setAuditError] = useState("");
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const sessionGeneration = useRef(0);
  const detailRequest = useRef(0);

  useEffect(() => {
    sessionGeneration.current += 1;
    let active = true;
    setLoading(true);
    setError("");
    setAuditError("");
    setRunError("");
    setClients([]);
    setClientsTruncated(false);
    setRuns([]);
    setRunTotalCount(0);
    setNextRunOffset(0);
    setLoadingMoreRuns(false);
    setEvents([]);
    setSelectedRun(null);
    setRunDetail(null);
    setDetailLoading(false);
    setExporting(false);
    void Promise.allSettled([
      loadClientDirectory(session),
      financeApi.listRuns(session),
      financeApi.listAuditEvents(session, { limit: 50, offset: 0 })
    ]).then(([clientResult, runResult, auditResult]) => {
      if (!active) return;
      if (clientResult.status === "fulfilled") {
        setClients(clientResult.value.items);
        setClientsTruncated(clientResult.value.truncated);
      } else setError(clientResult.reason instanceof Error ? clientResult.reason.message : "Could not load client names.");
      if (runResult.status === "fulfilled") {
        setRuns(runResult.value.items);
        setRunTotalCount(runResult.value.total_count ?? runResult.value.items.length);
        setNextRunOffset(runResult.value.items.length);
        setSelectedRun(current => current && runResult.value.items.some(run => run.id === current.id) ? current : runResult.value.items[0] || null);
      } else {
        setError(runResult.reason instanceof Error ? runResult.reason.message : "Could not load saved reconciliation runs.");
      }
      if (auditResult.status === "fulfilled") {
        setEvents(auditResult.value.items);
        setAuditError("");
      } else {
        setEvents([]);
        setAuditError(auditResult.reason instanceof Error ? auditResult.reason.message : "Audit history is unavailable for this organization role.");
      }
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [session.accessToken, session.organizationId, refreshKey]);

  useEffect(() => {
    const requestId = ++detailRequest.current;
    let active = true;
    if (!selectedRun) { setRunDetail(null); setExporting(false); return; }
    setExporting(false);
    setDetailLoading(true);
    setRunError("");
    setMatchOffset(0);
    financeApi.getRun(session, selectedRun.id, 0).then(detail => {
      if (active && requestId === detailRequest.current) setRunDetail(detail);
    }).catch(caught => {
      if (active && requestId === detailRequest.current) setRunError(caught instanceof Error ? caught.message : "Could not load this run.");
    }).finally(() => { if (active && requestId === detailRequest.current) setDetailLoading(false); });
    return () => { active = false; };
  }, [session.accessToken, session.organizationId, selectedRun?.id]);

  const loadMoreRuns = async () => {
    if (loadingMoreRuns || nextRunOffset > MAX_RUN_OFFSET || nextRunOffset >= runTotalCount) return;
    const generation = sessionGeneration.current;
    const offset = nextRunOffset;
    setLoadingMoreRuns(true);
    setError("");
    try {
      const page = await financeApi.listRuns(session, undefined, { limit: 100, offset });
      if (generation !== sessionGeneration.current) return;
      setRuns(current => {
        const known = new Set(current.map(run => run.id));
        return [...current, ...page.items.filter(run => !known.has(run.id))];
      });
      setNextRunOffset(offset + page.items.length);
      setRunTotalCount(page.items.length < 100 ? offset + page.items.length : (page.total_count ?? runTotalCount));
    } catch (caught) {
      if (generation === sessionGeneration.current) {
        setError(caught instanceof Error ? caught.message : "Could not load older reconciliation runs.");
      }
    } finally {
      if (generation === sessionGeneration.current) setLoadingMoreRuns(false);
    }
  };

  const clientNames = useMemo(() => new Map(clients.map(client => [client.id, client.display_name])), [clients]);
  const selectedClientName = selectedRun ? clientNames.get(selectedRun.client_id) || "Client unavailable" : "";
  const exactCount = runDetail?.category_counts.exact ?? 0;
  const reviewCount = runDetail ? runDetail.result_count - exactCount : 0;

  const loadPage = async (nextOffset: number) => {
    if (!selectedRun || detailLoading) return;
    const generation = sessionGeneration.current;
    const requestId = ++detailRequest.current;
    const runId = selectedRun.id;
    setDetailLoading(true);
    setRunError("");
    try {
      const detail = await financeApi.getRun(session, runId, nextOffset);
      if (generation !== sessionGeneration.current || requestId !== detailRequest.current) return;
      setRunDetail(detail);
      setMatchOffset(nextOffset);
    } catch (caught) {
      if (generation === sessionGeneration.current && requestId === detailRequest.current) {
        setRunError(caught instanceof Error ? caught.message : "Could not load this result page.");
      }
    } finally {
      if (generation === sessionGeneration.current && requestId === detailRequest.current) setDetailLoading(false);
    }
  };

  const handleExport = async () => {
    if (!selectedRun || !runDetail || exporting) return;
    if (selectedRun.result_count > 10_000) {
      setRunError("This run exceeds the supported export paging range. Export is limited to 10,000 classifications in this development POC.");
      return;
    }
    const generation = sessionGeneration.current;
    const requestId = detailRequest.current;
    const runId = selectedRun.id;
    setExporting(true);
    setRunError("");
    try {
      const offsets = Array.from({ length: Math.ceil(selectedRun.result_count / 100) }, (_, index) => index * 100);
      const pages: ApiRun[] = [];
      for (let index = 0; index < offsets.length; index += 5) {
        const batch = await Promise.all(offsets.slice(index, index + 5).map(offset =>
          financeApi.getRun(session, runId, offset)
        ));
        if (generation !== sessionGeneration.current || requestId !== detailRequest.current) return;
        pages.push(...batch);
      }
      if (generation !== sessionGeneration.current || requestId !== detailRequest.current) return;
      const complete = { ...(pages[0] || runDetail), matches: pages.flatMap(page => page.matches) };
      exportRun(complete, selectedRun, selectedClientName);
    } catch (caught) {
      if (generation === sessionGeneration.current && requestId === detailRequest.current) {
        setRunError(caught instanceof Error ? caught.message : "Could not export the saved workpaper.");
      }
    } finally {
      if (generation === sessionGeneration.current && requestId === detailRequest.current) setExporting(false);
    }
  };

  return <div className="workflow-page persistent-reports">
    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Saved reconciliation reports</h3><p>Server-backed runs for the selected organization</p></div><button className="text-action" type="button" onClick={() => setRefreshKey(value => value + 1)} disabled={loading}><RefreshCw size={14}/> Refresh</button></div>
      {error && <div className="import-error" role="alert"><AlertCircle size={16}/>{error}</div>}
      {clientsTruncated && <p className="settings-preview-note" role="status">Client names are loaded up to the 10,000-record safety limit. Older reports remain available, but names outside the loaded directory may display as unavailable.</p>}
      {loading ? <div className="muted-cell report-loading"><LoaderCircle className="spin-icon" size={15}/> Loading saved reports…</div> : runs.length === 0 ? <div className="report-empty"><FileSpreadsheet size={24}/><strong>No saved reconciliation runs yet</strong><span>Complete a persistent reconciliation for an active client to create a report here.</span></div> : <div className="persistent-report-grid">
        <div className="persistent-run-list">
          <div className="report-list-heading">RUN HISTORY <span>{runs.length.toLocaleString("en-IN")} / {runTotalCount.toLocaleString("en-IN")}</span></div>
          {runs.map(run => <button type="button" key={run.id} className={`persistent-run-row ${selectedRun?.id === run.id ? "selected" : ""}`} onClick={() => setSelectedRun(run)}>
            <span className="run-row-icon"><FileSpreadsheet size={16}/></span>
            <span className="run-row-copy"><strong>{clientNames.get(run.client_id) || "Client unavailable"}</strong><small>{dateLabel(run.created_at)}</small><small>{run.result_count.toLocaleString("en-IN")} classifications · {run.rules_version}</small></span>
            <span className={`run-status ${run.status === "completed" ? "complete" : "pending"}`}>{run.status}</span>
          </button>)}
          {nextRunOffset <= MAX_RUN_OFFSET && nextRunOffset < runTotalCount && <button className="button button-secondary" type="button" onClick={() => void loadMoreRuns()} disabled={loadingMoreRuns}>
            {loadingMoreRuns ? <><LoaderCircle className="spin-icon" size={14}/> Loading older runs…</> : `Load older runs (${(runTotalCount - nextRunOffset).toLocaleString("en-IN")} remaining)`}
          </button>}
          {nextRunOffset > MAX_RUN_OFFSET && runs.length < runTotalCount && <p className="settings-preview-note" role="status">The report history display reached the API's 10,100-record paging limit.</p>}
        </div>
        <div className="persistent-run-detail">
          {!selectedRun ? <div className="report-empty">Select a saved run.</div> : <>
            <div className="report-detail-heading"><div><span className="settings-kicker">SAVED WORKPAPER</span><h3>{selectedClientName}</h3><p>{selectedRun.id}</p></div><button className="button button-primary" type="button" onClick={() => void handleExport()} disabled={!runDetail || detailLoading || exporting || selectedRun.status !== "completed"}>{exporting ? <LoaderCircle className="spin-icon" size={14}/> : <Download size={14}/>} Export CSV</button></div>
            <div className="report-metrics">
              <div className="report-metric"><span>Classifications</span><strong>{selectedRun.result_count.toLocaleString("en-IN")}</strong><small>Saved result rows</small></div>
              <div className="report-metric"><span>Exact matches</span><strong>{exactCount.toLocaleString("en-IN")}</strong><small>Not an ITC eligibility decision</small></div>
              <div className="report-metric"><span>Review required</span><strong>{reviewCount.toLocaleString("en-IN")}</strong><small>Needs human review</small></div>
            </div>
            {runError && <div className="import-error" role="alert"><AlertCircle size={15}/>{runError}</div>}
            {detailLoading ? <div className="muted-cell report-loading"><LoaderCircle className="spin-icon" size={15}/> Loading result detail…</div> : runDetail && <>
              <div className="table-wrap"><table><thead><tr><th>CLASSIFICATION</th><th>INVOICE</th><th>DIFFERENCES</th><th>SOURCE ROWS</th></tr></thead><tbody>
                {runDetail.matches.map(match => <tr key={match.id}><td>{match.classification.replaceAll("_"," ")}</td><td><strong>{match.difference_summary.match_key.invoice_number}</strong><small className="sub-cell">{match.difference_summary.match_key.supplier_gstin}</small></td><td>{match.difference_summary.differences.length ? match.difference_summary.differences.map(item => item.field).join(", ") : "—"}</td><td className="muted-cell">2B: {match.difference_summary.gstr2b_source_rows.join(", ") || "—"}<br/>Purchase: {match.difference_summary.purchase_source_rows.join(", ") || "—"}</td></tr>)}
                {runDetail.matches.length === 0 && <tr><td colSpan={4} className="muted-cell">No saved classifications in this result page.</td></tr>}
              </tbody></table></div>
              <div className="client-pagination"><span>Showing {runDetail.result_count === 0 ? 0 : matchOffset + 1}–{Math.min(matchOffset + runDetail.matches.length, runDetail.result_count)} of {runDetail.result_count}</span><div><button className="button button-secondary" type="button" disabled={detailLoading || matchOffset === 0} onClick={() => void loadPage(Math.max(0, matchOffset - 100))}><ChevronLeft size={14}/> Previous</button><button className="button button-secondary" type="button" disabled={detailLoading || matchOffset + 100 >= runDetail.result_count} onClick={() => void loadPage(matchOffset + 100)}>Next <ChevronRight size={14}/></button></div></div>
            </>}
          </>}
        </div>
      </div>}
      <p className="settings-preview-note">Reports are read from persisted reconciliation results and source-row lineage. CSV export is formula-safe. This remains a development-only synthetic-data POC.</p>
    </section>

    <section className="panel full-panel audit-panel">
      <div className="panel-heading"><div><h3><ClipboardList size={17}/> Activity & audit</h3><p>Append-only events recorded by the server</p></div><span className="demo-tag-inline">SERVER HISTORY</span></div>
      {auditError && <div className="import-error" role="alert"><AlertCircle size={15}/>{auditError}</div>}
      {loading ? <div className="muted-cell report-loading"><LoaderCircle className="spin-icon" size={15}/> Loading activity…</div> : events.length === 0 ? <div className="report-empty"><ShieldCheck size={22}/><strong>No audit events available</strong><span>Events appear after supported workspace actions.</span></div> : <div className="audit-event-list">{events.map(event => <div className="audit-event-row" key={event.id}><span className="audit-event-icon"><Activity size={15}/></span><div><strong>{event.event_type.replaceAll("."," · ")}</strong><small>{event.entity_type} · {(event.entity_id ? event.entity_id.slice(0,8) + "…" : "—")}…</small></div><time>{dateLabel(event.occurred_at)}</time></div>)}</div>}
      <p className="settings-preview-note">Audit events are immutable history records. This view is read-only; it does not expose provider identities or allow event modification.</p>
    </section>
  </div>;
}
