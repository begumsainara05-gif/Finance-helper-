import { useEffect, useState } from "react";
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
  match_key: { supplier_gstin: string; document_type: string; invoice_number: string };
  gstr2b_rows: number[];
  purchase_rows: number[];
  differences: { field: string; gstr2b_value: string; purchase_value: string }[];
  explanation: string;
};
type RunHistoryItem = { id: string; createdAt: string; gstr2bCount: number; purchaseCount: number; resultCount: number; exactCount: number; reviewCount: number; duplicateCount: number; missingCount: number };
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
  const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "finance-helper-standard-template.csv";
  anchor.click();
  URL.revokeObjectURL(url);
}

function downloadReconciliationCsv(result: ReconciliationResult, gstrPreview: ImportPreview | null, purchasePreview: ImportPreview | null) {
  const headers = ["category","supplier_gstin","document_type","invoice_number","gstr2b_source_rows","purchase_source_rows","field_differences","explanation"];
  const rows = result.results.map(item => [
    item.category,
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
  const csv = [...metadata,headers,...rows].map(row=>row.map(value=>{
    const raw = String(value ?? "");
    const safe = /^\s*[=+@-]/.test(raw) ? "'" + raw : raw;
    return "\"" + safe.replace(/"/g,'""') + "\"";
  }).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\uFEFF",csv], { type: "text/csv;charset=utf-8" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "finance-helper-reconciliation-preview.csv";
  anchor.click();
  URL.revokeObjectURL(url);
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
  const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = sourceType === "gstr2b" ? "finance-helper-synthetic-gstr2b.csv" : "finance-helper-synthetic-purchase-register.csv";
  anchor.click();
  URL.revokeObjectURL(url);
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

function FilePicker({label,description,file,onChange,preview,disabled}:{label:string;description:string;file:File|null;onChange:(file:File|null)=>void;preview:ImportPreview|null;disabled:boolean}) {
  return <label className={`import-file-card ${disabled ? "is-disabled" : ""}`}>
    <span className="import-file-icon"><FileSpreadsheet size={19}/></span>
    <span className="import-file-copy"><strong>{label}</strong><small>{description}</small><b>{file ? file.name : "Choose a CSV file"}</b></span>
    <span className="import-file-action"><Upload size={15}/>{file ? "Change" : "Browse"}</span>
    <input type="file" accept=".csv,text/csv" disabled={disabled} onChange={event=>{onChange(event.currentTarget.files?.[0] ?? null);event.currentTarget.value="";}}/>
    {preview && <span className="import-file-count"><CheckCircle2 size={14}/> {preview.valid_record_count} valid rows · {preview.invalid_record_count} errors</span>}
  </label>;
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

  const runPreview = async () => {
    if (!gstrFile || !purchaseFile || busy) return;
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
  };

  return <div className="import-workspace">
    <section className="panel full-panel import-panel">
      <div className="panel-heading"><div><h3>Start a reconciliation</h3><p>Upload two files using the Finance Helper standard CSV format</p><span className={`api-state ${apiStatus}`}>{apiStatus === "checking" ? "Checking API…" : apiStatus === "online" ? "API connected · Preview only" : "API offline · Start the development backend"}</span></div><div className="import-download-actions"><button className="text-action" type="button" onClick={downloadTemplate}><Download size={14}/> CSV template</button><button className="text-action" type="button" onClick={()=>downloadSyntheticSample("gstr2b")}><Download size={14}/> Sample GSTR-2B</button><button className="text-action" type="button" onClick={()=>downloadSyntheticSample("purchase_register")}><Download size={14}/> Sample purchase register</button></div></div>
      <div className="import-safety-note"><ShieldAlert size={17}/><span><strong>Development preview only.</strong> Use synthetic test data, never real taxpayer files. No files or records are saved; authentication and tenant isolation are not implemented.</span></div>
      <div className="import-file-grid">
        <FilePicker label="GSTR-2B records" description="The standard CSV representation of GSTR-2B rows" file={gstrFile} onChange={file=>{setGstrFile(file);setGstrPreview(null);setPurchasePreview(null);setResult(null);onResult(null);setError("");}} preview={gstrPreview} disabled={busy}/>
        <FilePicker label="Purchase register" description="The matching standard CSV representation" file={purchaseFile} onChange={file=>{setPurchaseFile(file);setGstrPreview(null);setPurchasePreview(null);setResult(null);onResult(null);setError("");}} preview={purchasePreview} disabled={busy}/>
      </div>
      <div className="import-actions"><button className="button button-primary" type="button" onClick={runPreview} disabled={!gstrFile || !purchaseFile || busy}>{busy ? <><LoaderCircle className="spin-icon" size={16}/> Validating & matching…</> : <><Play size={15}/> Validate & reconcile</>}</button><button className="button button-secondary" type="button" onClick={reset} disabled={busy}>Clear</button><span>Maximum 4 MiB and 5,000 rows per file</span></div>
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
      <div className="panel-heading"><div><h3>Reconciliation preview</h3><p>Rules {result.rules_version} · {result.gstr2b_count.toLocaleString()} GSTR-2B rows compared with {result.purchase_count.toLocaleString()} purchase rows</p></div><div className="import-result-actions"><button className="text-action" type="button" onClick={()=>downloadReconciliationCsv(result,gstrPreview,purchasePreview)}><Download size={14}/> Export results CSV</button><span className="demo-tag-inline">NOT SAVED</span></div></div>
      <div className="result-count-grid">
        {[
          ["Exact matches",result.category_counts.exact_match || 0,"exact_match"],
          ["Field differences",result.category_counts.partial_match || 0,"partial_match"],
          ["Duplicate candidates",result.category_counts.duplicate_candidate || 0,"duplicate_candidate"],
          ["Missing in purchase",result.category_counts.missing_in_purchase_register || 0,"missing_in_purchase_register"],
          ["Missing in GSTR-2B",result.category_counts.missing_in_gstr2b || 0,"missing_in_gstr2b"]
        ].map(([label,count,key])=><div className={`result-count-card ${key}`} key={String(key)}><span>{label}</span><strong>{Number(count).toLocaleString()}</strong></div>)}
      </div>
      <div className="table-wrap"><table className="result-table"><thead><tr><th>CLASSIFICATION</th><th>SUPPLIER GSTIN</th><th>DOCUMENT</th><th>GSTR-2B ROW</th><th>PURCHASE ROW</th><th>DETAIL</th></tr></thead><tbody>
        {visibleResults.map((item,index)=><tr key={`${item.match_key.invoice_number}-${index}`}><td><span className={`result-category ${item.category}`}>{item.category.replaceAll("_"," ")}</span></td><td>{item.match_key.supplier_gstin}</td><td>{item.match_key.invoice_number}</td><td>{item.gstr2b_rows.join(", ") || "—"}</td><td>{item.purchase_rows.join(", ") || "—"}</td><td>{item.differences.length ? item.differences.map(diff=>`${diff.field}: ${diff.gstr2b_value} → ${diff.purchase_value}`).join("; ") : item.explanation}</td></tr>)}
      </tbody></table></div>
      <div className="result-pagination"><span>Showing {result.results.length ? resultPage * pageSize + 1 : 0}–{Math.min((resultPage + 1) * pageSize,result.results.length)} of {result.results.length} classifications</span><div><button className="button button-secondary" type="button" disabled={resultPage===0} onClick={()=>setResultPage(page=>Math.max(0,page-1))}>Previous</button><button className="button button-secondary" type="button" disabled={resultPage>=pageCount-1} onClick={()=>setResultPage(page=>Math.min(pageCount-1,page+1))}>Next</button></div></div>
      <p className="reconciliation-disclaimer">{result.disclaimer} Identical keys are not proof of ITC eligibility. All classifications require professional review.</p>
    </section>}
  </div>;
}
