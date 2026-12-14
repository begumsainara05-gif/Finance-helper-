import { useEffect, useRef, useState } from "react";
import { useFinanceAuth } from "../auth/FinanceAuthProvider";
import { financeApi, type ApiClient, type ApiImport } from "../api/financeApi";
import { downloadCsvFile, escapeCsvCell } from "../utils/downloadCsv";
import { AlertCircle, CheckCircle2, FileSpreadsheet, LoaderCircle, Upload, Download, Play, ShieldAlert } from "lucide-react";

type SourceType = "gstr2b" | "purchase_register";
type InvoiceRecord = {
  supplier_gstin: string;
  recipient_gstin: string;
  document_type: "invoice" | "credit_note" | "debit_note";
  invoice_number: string;
  invoice_date: string;
  taxable_value: string;
  igst: string;
  cgst: string;
  sgst: string;
  cess: string;
  source_row: number;
};
type ImportPreview = {
  source_type: SourceType;
  file_sha256: string;
  valid_record_count: number;
  invalid_record_count: number;
  records: InvoiceRecord[];
  preview: InvoiceRecord[];
  errors: { row: number; message: string }[];
  errors_truncated: boolean;
  persisted: false;
};
type MatchResult = {
  category: string;
  rule_id?: string;
  requires_manual_review?: boolean;
  review_reason?: string | null;
  match_key: { supplier_gstin: string; document_type: string; invoice_number: string };
  gstr2b_rows: number[];
  purchase_rows: number[];
  differences: { field: string; gstr2b_value: string; purchase_value: string }[];
  explanation: string;
};
type RunHistoryItem = { id: string; createdAt: string; gstr2bCount: number; purchaseCount: number; resultCount: number; exactCount: number; reviewCount: number; duplicateCount: number; missingCount: number };
type PersistedRunItem = { id: string; status: string; result_count: number; created_at: string; completed_at: string | null };
export type ReconciliationResult = {
  rules_version: string;
  gstr2b_count: number;
  purchase_count: number;
  result_count: number;
  category_counts: Record<string, number>;
  results: MatchResult[];
  disclaimer: string;
};

const MAX_FILE_BYTES = 4 * 1024 * 1024;
const CLIENT_PAGE_SIZE = 100;
const MAX_SELECTABLE_CLIENTS = 10_000;

async function loadActiveClients(session: { accessToken: string; organizationId: string }): Promise<{ items: ApiClient[]; truncated: boolean }> {
  const first = await financeApi.listClients(session, {
    limit: CLIENT_PAGE_SIZE,
    offset: 0,
    status: "active"
  });
  const totalCount = Number.isFinite(first.total_count) ? first.total_count : first.items.length;
  const targetCount = Math.min(totalCount, MAX_SELECTABLE_CLIENTS);
  const items = [...first.items];
  const offsets = Array.from(
    { length: Math.ceil(Math.max(0, targetCount - items.length) / CLIENT_PAGE_SIZE) },
    (_, index) => items.length + index * CLIENT_PAGE_SIZE
  );

  for (let index = 0; index < offsets.length; index += 5) {
    const pages = await Promise.all(offsets.slice(index, index + 5).map(offset =>
      financeApi.listClients(session, { limit: CLIENT_PAGE_SIZE, offset, status: "active" })
    ));
    for (const page of pages) items.push(...page.items);
    if (pages.some(page => page.items.length < CLIENT_PAGE_SIZE)) break;
  }

  const uniqueItems = [...new Map(items.map(client => [client.id, client])).values()]
    .filter(client => client.status === "active")
    .slice(0, MAX_SELECTABLE_CLIENTS);
  return { items: uniqueItems, truncated: totalCount > uniqueItems.length };
}

function errorMessage(payload: any): string {
  if (typeof payload?.detail === "string") return payload.detail;
  if (Array.isArray(payload?.detail)) return payload.detail.map((item: any) => item.msg || "Invalid request").join("; ");
  if (payload?.detail?.message) return payload.detail.message;
  return "The preview request could not be completed.";
}

async function readApiResponse(response: Response): Promise<any> {
  let payload: any;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`The preview API returned an unreadable response (HTTP ${response.status}).`);
  }
  if (!response.ok) throw new Error(errorMessage(payload));
  return payload;
}

function downloadTemplate() {
  const content = [
    "supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,taxable_value,igst,cgst,sgst,cess",
    "18AABCA1234F1Z5,18AACCN5678G1Z2,invoice,INV-001,2026-11-01,1000.00,180.00,0.00,0.00,0.00"
  ].join("\r\n");
  downloadCsvFile([content], "finance-helper-standard-template.csv");
}

function downloadReconciliationCsv(result: ReconciliationResult, gstrPreview: ImportPreview | null, purchasePreview: ImportPreview | null) {
  const headers = ["category","rule_id","requires_manual_review","review_reason","supplier_gstin","document_type","invoice_number","gstr2b_source_rows","purchase_source_rows","field_differences","explanation"];
  const rows = result.results.map(item => [
    item.category,
    item.rule_id ?? "legacy-result",
    item.requires_manual_review === true ? "yes" : "no",
    item.review_reason ?? "",
    item.match_key.supplier_gstin,
    item.match_key.document_type,
    item.match_key.invoice_number,
    item.gstr2b_rows.join("; "),
    item.purchase_rows.join("; "),
    item.differences.map(diff=>`${diff.field}: GSTR-2B=${diff.gstr2b_value}; Purchase=${diff.purchase_value}`).join(" | "),
    item.explanation
  ]);
  const metadata = [
    ["Finance Helper reconciliation preview workpaper"],
    ["Rules version", result.rules_version],
    ["Generated at", new Date().toISOString()],
    ["GSTR-2B file SHA-256", gstrPreview?.file_sha256 ?? "Unavailable"],
    ["Purchase register file SHA-256", purchasePreview?.file_sha256 ?? "Unavailable"],
    ["GSTR-2B record count", result.gstr2b_count],
    ["Purchase register record count", result.purchase_count],
    ["Classification count", result.result_count],
    [],
    ["Category", "Count"],
    ...Object.entries(result.category_counts)
  ];
  const csv = [...metadata,headers,...rows].map(row=>row.map(escapeCsvCell).join(",")).join("\r\n");
  downloadCsvFile(["\uFEFF", csv], "finance-helper-reconciliation-preview.csv");
}

function downloadSyntheticSample(sourceType: SourceType) {
  const header = "supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,taxable_value,igst,cgst,sgst,cess";
  const supplier = "18AABCA1234F1Z5";
  const recipient = "18AACCN5678G1Z2";
  const rows = sourceType === "gstr2b" ? [
    [supplier,recipient,"invoice","INV-001","2026-11-01","1000.00","180.00","0.00","0.00","0.00"],
    [supplier,recipient,"invoice","INV-002","2026-11-02","500.00","90.00","0.00","0.00","0.00"],
    [supplier,recipient,"invoice","INV-003","2026-11-03","750.00","135.00","0.00","0.00","0.00"],
    [supplier,recipient,"invoice","DUP-100","2026-11-04","300.00","54.00","0.00","0.00","0.00"],
    [supplier,recipient,"invoice","DUP-100","2026-11-04","300.00","54.00","0.00","0.00","0.00"]
  ] : [
    [supplier,recipient,"invoice","INV-001","2026-11-01","1000.00","180.00","0.00","0.00","0.00"],
    [supplier,recipient,"invoice","INV-002","2026-11-02","550.00","99.00","0.00","0.00","0.00"],
    [supplier,recipient,"invoice","INV-004","2026-11-05","125.00","22.50","0.00","0.00","0.00"],
    [supplier,recipient,"invoice","DUP-100","2026-11-04","300.00","54.00","0.00","0.00","0.00"]
  ];
  const content = [header,...rows.map(row=>row.join(","))].join("\r\n");
  downloadCsvFile([content], sourceType === "gstr2b" ? "finance-helper-synthetic-gstr2b.csv" : "finance-helper-synthetic-purchase-register.csv");
}

async function uploadPreview(file: File, sourceType: SourceType): Promise<ImportPreview> {
  if (file.size > MAX_FILE_BYTES) throw new Error(`${file.name} exceeds the 4 MiB file limit.`);
  const response = await fetch(`/api/v1/reconciliation/imports/preview?source_type=${sourceType}`, {
    method: "POST",
    headers: { "Content-Type": "text/csv" },
    body: file
  });
  const payload = await readApiResponse(response);
  return payload as ImportPreview;
}

function formatFileSize(bytes: number): string {
  return bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KiB` : `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

function FilePicker({label,description,file,onChange,onInvalid,preview,disabled}:{label:string;description:string;file:File|null;onChange:(file:File|null)=>void;onInvalid:(message:string)=>void;preview:ImportPreview|null;disabled:boolean}) {
  return <label className={`import-file-card ${disabled ? "is-disabled" : ""}`}>
    <span className="import-file-icon"><FileSpreadsheet size={19}/></span>
    <span className="import-file-copy"><strong>{label}</strong><small>{description}</small><b>{file ? file.name : "Choose a CSV file"}</b>{file && <small className="import-file-size">{formatFileSize(file.size)} · CSV selected</small>}</span>
    <span className="import-file-action"><Upload size={15}/>{file ? "Change" : "Browse"}</span>
    <input aria-label={label} type="file" accept=".csv,text/csv" disabled={disabled} onChange={event=>{
      const selected=event.currentTarget.files?.[0] ?? null;
      event.currentTarget.value="";
      if (!selected) { onChange(null); onInvalid(""); return; }
      const message = selected.size === 0 ? "The selected CSV file is empty."
        : selected.size > MAX_FILE_BYTES ? `${selected.name} exceeds the 4 MiB file limit.`
        : !selected.name.toLowerCase().endsWith(".csv") ? "Choose a file with the .csv extension."
        : "";
      if (message) { onChange(null); onInvalid(message); return; }
      onInvalid("");
      onChange(selected);
    }}/>
    {preview && <span className="import-file-count"><CheckCircle2 size={14}/> {preview.valid_record_count} valid rows · {preview.invalid_record_count} errors</span>}
  </label>;
}

async function readFileBytes(file: File): Promise<ArrayBuffer> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error || new Error("The selected CSV file could not be read."));
    reader.readAsArrayBuffer(file);
  });
}

async function fileIdempotencyKey(file: File, clientId: string, sourceType: SourceType): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", await readFileBytes(file)));
  const hex = Array.from(digest, value => value.toString(16).padStart(2, "0")).join("");
  return `fh-${sourceType}-${clientId}-${hex}`;
}

function mapPersistedRun(
  run: Awaited<ReturnType<typeof financeApi.getRun>>,
  gstrCount: number,
  purchaseCount: number
): ReconciliationResult {
  const categoryMap: Record<string, string> = {
    exact: "exact_match",
    partial: "partial_match",
    duplicate_candidate: "duplicate_candidate",
    missing_gstr2b: "missing_in_gstr2b",
    missing_purchase_register: "missing_in_purchase_register"
  };
  const categoryCounts: Record<string, number> = {};
  Object.entries(run.category_counts).forEach(([key, count]) => {
    categoryCounts[categoryMap[key] || key] = count;
  });
  return {
    rules_version: run.rules_version,
    gstr2b_count: gstrCount,
    purchase_count: purchaseCount,
    result_count: run.result_count,
    category_counts: categoryCounts,
    results: run.matches.map(match => {
      const summary = match.difference_summary;
      return {
        category: categoryMap[match.classification] || match.classification,
        match_key: summary.match_key,
        gstr2b_rows: summary.gstr2b_source_rows || [],
        purchase_rows: summary.purchase_source_rows || [],
        differences: summary.differences || [],
        explanation: summary.explanation || ""
      };
    }),
    disclaimer: "Persisted comparison workpaper only. This is not an ITC eligibility determination, GST filing or tax opinion."
  };
}

export function ReconciliationWorkspace({onResult}:{onResult:(result:ReconciliationResult|null)=>void}) {
  const [apiStatus,setApiStatus] = useState<"checking"|"online"|"offline">("checking");
  useEffect(() => {
    let active = true;
    fetch("/api/v1/health")
      .then(response => { if (!response.ok) throw new Error("API unavailable"); return response.json(); })
      .then(() => { if (active) setApiStatus("online"); })
      .catch(() => { if (active) setApiStatus("offline"); });
    return () => { active = false; };
  }, []);
  const [gstrFile,setGstrFile] = useState<File|null>(null);
  const [purchaseFile,setPurchaseFile] = useState<File|null>(null);
  const [gstrPreview,setGstrPreview] = useState<ImportPreview|null>(null);
  const [purchasePreview,setPurchasePreview] = useState<ImportPreview|null>(null);
  const [result,setResult] = useState<ReconciliationResult|null>(null);
  const [resultPage,setResultPage] = useState(0);
  const [runHistory,setRunHistory] = useState<RunHistoryItem[]>([]);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const { accessToken, organizationId } = useFinanceAuth();
  const session = accessToken && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(organizationId)
    ? { accessToken, organizationId }
    : null;
  const [clients,setClients] = useState<ApiClient[]>([]);
  const [clientsLoading,setClientsLoading] = useState(false);
  const [clientsTruncated,setClientsTruncated] = useState(false);
  const [selectedClientId,setSelectedClientId] = useState("");
  const [persistedImports,setPersistedImports] = useState<ApiImport[]>([]);
  const [persistedRuns,setPersistedRuns] = useState<PersistedRunItem[]>([]);
  const [persistentBusy,setPersistentBusy] = useState(false);
  const [persistentError,setPersistentError] = useState("");
  const [persistentSuccess,setPersistentSuccess] = useState("");
  const [resultSource,setResultSource] = useState<"preview"|"persisted">("preview");
  const isProcessing = busy || persistentBusy;
  const sessionGeneration = useRef(0);

  useEffect(() => {
    sessionGeneration.current += 1;
    setPersistentBusy(false);
    setPersistentError("");
    setPersistentSuccess("");
    setPersistedImports([]);
    setPersistedRuns([]);
    setResult(null);
    setResultPage(0);
    setResultSource("preview");
    setGstrPreview(null);
    setPurchasePreview(null);
    onResult(null);
    let active = true;
    setClients([]);
    setSelectedClientId("");
    setClientsTruncated(false);
    if (!session) {
      setClientsLoading(false);
      setPersistedImports([]);
      setPersistedRuns([]);
      setPersistentError("");
      setPersistentSuccess("");
      return;
    }
    setClientsLoading(true);
    loadActiveClients(session).then(payload => {
      if (!active) return;
      setClients(payload.items);
      setClientsTruncated(payload.truncated);
      setSelectedClientId(payload.items[0]?.id || "");
    }).catch(caught => {
      if (active) setPersistentError(caught instanceof Error ? caught.message : "Could not load client workspaces.");
    }).finally(() => {
      if (active) setClientsLoading(false);
    });
    return () => {
      active = false;
      sessionGeneration.current += 1;
    };
  }, [accessToken, organizationId]);

  useEffect(() => {
    let active = true;
    if (!session || !selectedClientId) {
      setPersistedImports([]);
      setPersistedRuns([]);
      return;
    }
    Promise.all([
      financeApi.listImports(session, selectedClientId),
      financeApi.listRuns(session, selectedClientId)
    ]).then(([imports, runs]) => {
      if (!active) return;
      setPersistedImports(imports.items);
      setPersistedRuns(runs.items);
      setPersistentError("");
    }).catch(caught => {
      if (active) setPersistentError(caught instanceof Error ? caught.message : "Could not load saved workspace history.");
    });
    return () => { active = false; };
  }, [accessToken, organizationId, selectedClientId]);

  const runPreview = async () => {
    if (!gstrFile || !purchaseFile || isProcessing) return;
    setBusy(true);
    setError("");
    setResult(null);
    setResultPage(0);
    onResult(null);
    setGstrPreview(null);
    setPurchasePreview(null);
    try {
      const [left,right] = await Promise.all([
        uploadPreview(gstrFile,"gstr2b"),
        uploadPreview(purchaseFile,"purchase_register")
      ]);
      setGstrPreview(left);
      setPurchasePreview(right);
      if (left.invalid_record_count || right.invalid_record_count) {
        throw new Error("Some rows failed validation. Correct the CSV errors and upload both files again before reconciling.");
      }
      if (!left.records.length || !right.records.length) {
        throw new Error("Both files must contain at least one valid data row.");
      }
      const response = await fetch("/api/v1/reconciliation/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gstr2b_records: left.records, purchase_records: right.records })
      });
      const payload = await readApiResponse(response);
      const completed = payload as ReconciliationResult;
      setResult(completed);
      setResultSource("preview");
      onResult(completed);
      setResultPage(0);
      setRunHistory(current => [{
        id: "RUN-" + Date.now(),
        createdAt: new Date().toLocaleString("en-IN"),
        gstr2bCount: completed.gstr2b_count,
        purchaseCount: completed.purchase_count,
        resultCount: completed.result_count,
        exactCount: completed.category_counts.exact_match || 0,
        reviewCount: completed.category_counts.partial_match || 0,
        duplicateCount: completed.category_counts.duplicate_candidate || 0,
        missingCount: (completed.category_counts.missing_in_gstr2b || 0) + (completed.category_counts.missing_in_purchase_register || 0)
      }, ...current].slice(0,5));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Something went wrong while preparing the preview.");
    } finally {
      setBusy(false);
    }
  };

  const runPersistent = async () => {
    if (!gstrFile || !purchaseFile || !session || !selectedClientId || isProcessing) return;
    const generation = sessionGeneration.current;
    const runSession = session;
    const clientId = selectedClientId;
    setPersistentBusy(true);
    setPersistentError("");
    setPersistentSuccess("");
    try {
      if (gstrFile.size > MAX_FILE_BYTES || purchaseFile.size > MAX_FILE_BYTES) {
        throw new Error("Each CSV file must be 4 MiB or smaller.");
      }
      const [gstrKey, purchaseKey] = await Promise.all([
        fileIdempotencyKey(gstrFile, clientId, "gstr2b"),
        fileIdempotencyKey(purchaseFile, clientId, "purchase_register")
      ]);
      if (generation !== sessionGeneration.current) return;
      const [gstrImport, purchaseImport] = await Promise.all([
        financeApi.createImport(runSession, clientId, "gstr2b", gstrFile, gstrKey),
        financeApi.createImport(runSession, clientId, "purchase_register", purchaseFile, purchaseKey)
      ]);
      if (generation !== sessionGeneration.current) return;
      if (gstrImport.status !== "completed" || purchaseImport.status !== "completed") {
        throw new Error("One or both imports failed validation. Review the import history and correct the source CSV files.");
      }
      if (gstrImport.invalid_record_count || purchaseImport.invalid_record_count) {
        const firstError = gstrImport.validation_summary?.errors?.[0] || purchaseImport.validation_summary?.errors?.[0];
        throw new Error(firstError ? `CSV validation error at row ${firstError.row}: ${firstError.message}` : "Some rows failed validation. Correct them before reconciliation.");
      }
      const runKey = `fh-run-${clientId}-${gstrImport.id}-${purchaseImport.id}`;
      const created = await financeApi.createRun(runSession, {
        client_id: clientId,
        gstr2b_import_job_id: gstrImport.id,
        purchase_register_import_job_id: purchaseImport.id
      }, runKey);
      if (generation !== sessionGeneration.current) return;
      const firstPage = await financeApi.getRun(runSession, created.id, 0);
      if (generation !== sessionGeneration.current) return;
      const pageOffsets = Array.from(
        { length: Math.ceil(Math.max(0, firstPage.result_count - firstPage.matches.length) / 100) },
        (_, index) => (index + 1) * 100
      );
      const remainingPages = await Promise.all(
        pageOffsets.map(offset => financeApi.getRun(runSession, created.id, offset))
      );
      if (generation !== sessionGeneration.current) return;
      const savedRun = { ...firstPage, matches: [...firstPage.matches, ...remainingPages.flatMap(page => page.matches)] };
      const completed = mapPersistedRun(savedRun, gstrImport.valid_record_count, purchaseImport.valid_record_count);
      setGstrPreview(null);
      setPurchasePreview(null);
      setResult(completed);
      setResultSource("persisted");
      onResult(completed);
      setResultPage(0);
      setPersistentSuccess(`Saved run ${created.id} with ${created.result_count.toLocaleString("en-IN")} classifications.`);
      const [imports, runs] = await Promise.all([
        financeApi.listImports(runSession, clientId),
        financeApi.listRuns(runSession, clientId)
      ]);
      if (generation !== sessionGeneration.current) return;
      setPersistedImports(imports.items);
      setPersistedRuns(runs.items);
    } catch (caught) {
      if (generation !== sessionGeneration.current) return;
      setPersistentError(caught instanceof Error ? caught.message : "The persistent reconciliation could not be completed.");
      try {
        const [imports, runs] = await Promise.all([
          financeApi.listImports(runSession, clientId),
          financeApi.listRuns(runSession, clientId)
        ]);
        if (generation !== sessionGeneration.current) return;
        setPersistedImports(imports.items);
        setPersistedRuns(runs.items);
      } catch {
        // Preserve the primary operation error; history can be refreshed after reconnecting.
      }
    } finally {
      if (generation === sessionGeneration.current) setPersistentBusy(false);
    }
  };

  const pageSize = 25;
  const pageCount = result ? Math.max(1, Math.ceil(result.results.length / pageSize)) : 1;
  const visibleResults = result ? result.results.slice(resultPage * pageSize, (resultPage + 1) * pageSize) : [];

  const reset = () => {
    setGstrFile(null);
    setPurchaseFile(null);
    setGstrPreview(null);
    setPurchasePreview(null);
    setResult(null);
    setResultPage(0);
    onResult(null);
    setError("");
    setPersistentError("");
    setPersistentSuccess("");
    setResultSource("preview");
  };

  return <div className="import-workspace">
    <section className="panel full-panel import-panel">
      <div className="panel-heading"><div><h3>Start a reconciliation</h3><p>Upload two files using the Finance Helper standard CSV format</p><span className={`api-state ${apiStatus}`}>{apiStatus === "checking" ? "Checking API…" : apiStatus === "online" ? "API connected · persistent mode requires sign-in" : "API offline · Start the development backend"}</span></div><div className="import-download-actions"><button className="text-action" type="button" onClick={downloadTemplate}><Download size={14}/> CSV template</button><button className="text-action" type="button" onClick={()=>downloadSyntheticSample("gstr2b")}><Download size={14}/> Sample GSTR-2B</button><button className="text-action" type="button" onClick={()=>downloadSyntheticSample("purchase_register")}><Download size={14}/> Sample purchase register</button></div></div>
      <div className="import-safety-note"><ShieldAlert size={17}/><span><strong>Development POC only.</strong> Use synthetic test data, never real taxpayer files. Preview mode is temporary; the authenticated workflow stores normalized records and audit metadata, but not original file bytes.</span></div>
      <div className="persistent-workspace-panel">
        <div className="persistent-panel-heading"><div><strong>Save to a client workspace</strong><span>Authenticate, choose an organization and client, then create a database-backed reconciliation workpaper.</span></div><span className="demo-tag-inline">DEVELOPMENT POC</span></div>
        {!accessToken ? <p className="persistent-hint">Connect an account in the top bar. OIDC sign-in must be configured by the deployment administrator.</p> : !session ? <p className="persistent-hint">Enter a valid organization UUID in the top bar. Membership and permissions are verified by the API.</p> : <>
          <label className="persistent-client-select">Client workspace
            <select aria-label="Persistent client workspace" value={selectedClientId} disabled={isProcessing || clientsLoading} onChange={event=>setSelectedClientId(event.target.value)}>
              <option value="">{clientsLoading ? "Loading active clients…" : "Choose an active client"}</option>
              {clients.map(client=><option key={client.id} value={client.id}>{client.display_name}</option>)}
            </select>
          </label>
          {clientsLoading && <p className="persistent-hint" role="status">Loading active client workspaces…</p>}
          {!clientsLoading && clients.length === 0 && <p className="persistent-hint">No active client workspaces are available for this organization, or your account lacks client-read access.</p>}
          {clientsTruncated && <p className="persistent-hint" role="status">The selector is limited to the first 10,000 active clients. Use the Clients workspace to search and manage the full directory.</p>}
          <button className="button button-primary" type="button" onClick={()=>void runPersistent()} disabled={!gstrFile || !purchaseFile || !selectedClientId || isProcessing}>
            {persistentBusy ? <><LoaderCircle className="spin-icon" size={16}/> Saving imports & reconciling…</> : "Save imports & run reconciliation"}
          </button>
        </>}
        {persistentError && <div className="import-error" role="alert"><AlertCircle size={16}/><span>{persistentError}</span></div>}
        {persistentSuccess && <div className="persistent-success" role="status"><CheckCircle2 size={16}/><span>{persistentSuccess}</span></div>}
      </div>
      {session && selectedClientId && <section className="panel full-panel saved-history-panel">
        <div className="panel-heading"><div><h3>Saved workspace history</h3><p>{clients.find(client=>client.id===selectedClientId)?.display_name || "Selected client"} · server-backed records</p></div><span className="demo-tag-inline">PERSISTED</span></div>
        <div className="saved-history-columns">
          <div><strong>Imports</strong>{persistedImports.length ? persistedImports.slice(0,6).map(item=><div className="saved-history-row" key={item.id}><span>{item.source_type === "gstr2b" ? "GSTR-2B" : "Purchase register"}</span><small>{item.valid_record_count} valid · {item.invalid_record_count} invalid</small><b className={item.status === "completed" ? "saved-status-good" : "saved-status-muted"}>{item.status}</b></div>) : <p className="persistent-hint">No saved imports yet.</p>}</div>
          <div><strong>Reconciliation runs</strong>{persistedRuns.length ? persistedRuns.slice(0,6).map(item=><div className="saved-history-row" key={item.id}><span>{item.id.slice(0,8)}…</span><small>{item.result_count} classifications</small><b className={item.status === "completed" ? "saved-status-good" : "saved-status-muted"}>{item.status}</b></div>) : <p className="persistent-hint">No saved runs yet.</p>}</div>
        </div>
      </section>}
      <div className="import-file-grid">
        <FilePicker label="GSTR-2B records" description="The standard CSV representation of GSTR-2B rows" file={gstrFile} onChange={file=>{setGstrFile(file);setGstrPreview(null);setPurchasePreview(null);setResult(null);onResult(null);setError("");setPersistentError("");setPersistentSuccess("");setResultSource("preview");}} onInvalid={message=>{setError(message);setGstrFile(null);setGstrPreview(null);setResult(null);onResult(null);}} preview={gstrPreview} disabled={isProcessing}/>
        <FilePicker label="Purchase register" description="The matching standard CSV representation" file={purchaseFile} onChange={file=>{setPurchaseFile(file);setGstrPreview(null);setPurchasePreview(null);setResult(null);onResult(null);setError("");setPersistentError("");setPersistentSuccess("");setResultSource("preview");}} onInvalid={message=>{setError(message);setPurchaseFile(null);setPurchasePreview(null);setResult(null);onResult(null);}} preview={purchasePreview} disabled={isProcessing}/>
      </div>
      <div className="import-actions"><button className="button button-primary" type="button" onClick={runPreview} disabled={!gstrFile || !purchaseFile || isProcessing}>{busy ? <><LoaderCircle className="spin-icon" size={16}/> Validating & matching…</> : <><Play size={15}/> Validate & reconcile</>}</button><button className="button button-secondary" type="button" onClick={reset} disabled={isProcessing}>Clear</button><span>Maximum 4 MiB and 5,000 rows per file</span></div>
      {error && <div className="import-error" role="alert"><AlertCircle size={16}/><span>{error}</span></div>}
      {(gstrPreview || purchasePreview) && <div className="import-validation-grid">
        {[{title:"GSTR-2B validation",preview:gstrPreview},{title:"Purchase register validation",preview:purchasePreview}].map(item=>item.preview&&<div className="validation-card" key={item.title}><strong>{item.title}</strong><span>{item.preview.valid_record_count} valid · {item.preview.invalid_record_count} invalid</span><small>SHA-256: {item.preview.file_sha256.slice(0,18)}…</small>{item.preview.errors.slice(0,4).map(issue=><p key={issue.row}>Row {issue.row}: {issue.message}</p>)}{(item.preview.errors.length > 4 || item.preview.errors_truncated) && <p>Additional validation errors are not shown here. Correct all invalid rows before running reconciliation.</p>}
          {item.preview.preview.length > 0 && <div className="staging-preview"><strong>First 5 validated rows</strong><div className="table-wrap"><table><thead><tr><th>ROW</th><th>INVOICE</th><th>DATE</th><th>TAXABLE VALUE</th></tr></thead><tbody>{item.preview.preview.slice(0,5).map(row=><tr key={row.source_row}><td>{row.source_row}</td><td>{row.invoice_number}</td><td>{row.invoice_date}</td><td>₹{Number(row.taxable_value).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2})}</td></tr>)}</tbody></table></div></div>}</div>)}
      </div>}
    </section>
    {runHistory.length > 0 && <section className="panel full-panel run-history-panel">
      <div className="panel-heading"><div><h3>Recent preview runs</h3><p>Last five successful runs in this browser session</p></div><span className="demo-tag-inline">SESSION ONLY</span></div>
      <div className="run-history-list">{runHistory.map(run=><div className="run-history-row" key={run.id}>
        <div><strong>{run.id}</strong><small>{run.createdAt}</small></div>
        <span>{run.gstr2bCount.toLocaleString()} GSTR-2B · {run.purchaseCount.toLocaleString()} purchase</span>
        <span>{run.resultCount.toLocaleString()} classifications</span>
        <span>{run.exactCount} exact · {run.reviewCount} differences · {run.duplicateCount} duplicates · {run.missingCount} missing</span>
      </div>)}</div>
      <p className="settings-preview-note">This history exists only while this page remains open. It is not stored on the server and is not a durable audit record.</p>
    </section>}
    {result && <section className="panel full-panel results-panel" aria-live="polite">
      <div className="panel-heading"><div><h3>{resultSource === "persisted" ? "Saved reconciliation workpaper" : "Reconciliation preview"}</h3><p>Rules {result.rules_version} · {result.gstr2b_count.toLocaleString()} GSTR-2B rows compared with {result.purchase_count.toLocaleString()} purchase rows</p></div><div className="import-result-actions"><button className="text-action" type="button" onClick={()=>downloadReconciliationCsv(result,gstrPreview,purchasePreview)}><Download size={14}/> Export results CSV</button><span className="demo-tag-inline">{resultSource === "persisted" ? "SAVED" : "NOT SAVED"}</span></div></div>
      <div className="result-count-grid">
        {[
          ["Exact matches",result.category_counts.exact_match || 0,"exact_match"],
          ["Field differences",result.category_counts.partial_match || 0,"partial_match"],
          ["Duplicate candidates",result.category_counts.duplicate_candidate || 0,"duplicate_candidate"],
          ["Missing in purchase",result.category_counts.missing_in_purchase_register || 0,"missing_in_purchase_register"],
          ["Missing in GSTR-2B",result.category_counts.missing_in_gstr2b || 0,"missing_in_gstr2b"]
        ].map(([label,count,key])=><div className={`result-count-card ${key}`} key={String(key)}><span>{label}</span><strong>{Number(count).toLocaleString()}</strong></div>)}
      </div>
      <div className="table-wrap"><table className="result-table"><thead><tr><th>CLASSIFICATION</th><th>SUPPLIER GSTIN</th><th>DOCUMENT</th><th>GSTR-2B ROW</th><th>PURCHASE ROW</th><th>RULE / REVIEW</th><th>DETAIL</th></tr></thead><tbody>
        {visibleResults.map((item,index)=><tr key={`${item.match_key.invoice_number}-${index}`}><td><span className={`result-category ${item.category}`}>{item.category.replaceAll("_"," ")}</span></td><td>{item.match_key.supplier_gstin}</td><td>{item.match_key.invoice_number}</td><td>{item.gstr2b_rows.join(", ") || "—"}</td><td>{item.purchase_rows.join(", ") || "—"}</td><td><strong>{item.rule_id ?? "Legacy result"}</strong>{item.requires_manual_review && <small className="result-review-reason">{item.review_reason}</small>}</td><td>{item.differences.length ? item.differences.map(diff=>`${diff.field}: ${diff.gstr2b_value} → ${diff.purchase_value}`).join("; ") : item.explanation}</td></tr>)}
      </tbody></table></div>
      <div className="result-pagination"><span>Showing {result.results.length ? resultPage * pageSize + 1 : 0}–{Math.min((resultPage + 1) * pageSize,result.results.length)} of {result.results.length} classifications</span><div><button className="button button-secondary" type="button" disabled={resultPage===0} onClick={()=>setResultPage(page=>Math.max(0,page-1))}>Previous</button><button className="button button-secondary" type="button" disabled={resultPage>=pageCount-1} onClick={()=>setResultPage(page=>Math.min(pageCount-1,page+1))}>Next</button></div></div>
      <p className="reconciliation-disclaimer">{result.disclaimer} Identical keys are not proof of ITC eligibility. All classifications require professional review.</p>
    </section>}
  </div>;
}
