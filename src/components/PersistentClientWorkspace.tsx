import { useEffect, useRef, useState } from "react";
import { financeApi, FinanceApiError, type ApiClient, type ApiSession } from "../api/financeApi";
import { AlertCircle, Archive, BriefcaseBusiness, CheckCircle2, ChevronLeft, ChevronRight, LoaderCircle, Plus, RefreshCw, Search, X } from "lucide-react";

const PAGE_SIZE = 25;

function initials(name: string): string {
  return name.trim().split(/\s+/).slice(0, 2).map(part => part[0]?.toUpperCase() || "").join("") || "CL";
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : new Intl.DateTimeFormat("en-IN", {
    day: "numeric", month: "short", year: "numeric"
  }).format(date);
}

export function PersistentClientWorkspace({ session, canManage }: {
  session: ApiSession;
  canManage: boolean;
}) {
  const [items, setItems] = useState<ApiClient[]>([]);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<"all" | "active" | "archived">("active");
  const [offset, setOffset] = useState(0);
  const [totalCount, setTotalCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [draftName, setDraftName] = useState("");
  const [nameError, setNameError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [archiveCandidate, setArchiveCandidate] = useState<string | null>(null);
  const sessionGeneration = useRef(0);

  useEffect(() => {
    sessionGeneration.current += 1;
    setSaving(false);
    setError("");
    setNotice("");
    setShowCreate(false);
    setDraftName("");
    setNameError("");
    setItems([]);
    setTotalCount(0);
    setOffset(0);
    setArchiveCandidate(null);
    return () => { sessionGeneration.current += 1; };
  }, [session.accessToken, session.organizationId]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    const timer = window.setTimeout(() => {
      const filterStatus = status === "all" ? undefined : status;
      void financeApi.listClients(session, {
        limit: PAGE_SIZE, offset, search, status: filterStatus
      }).then(result => {
        if (!active) return;
        setItems(result.items);
        setTotalCount(result.total_count);
      }).catch(caught => {
        if (!active) return;
        setError(caught instanceof FinanceApiError
          ? caught.message
          : caught instanceof Error ? caught.message : "Could not load client workspaces.");
      }).finally(() => {
        if (active) setLoading(false);
      });
    }, search ? 250 : 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [session.accessToken, session.organizationId, offset, search, status, refreshKey]);

  const create = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const normalized = draftName.trim().replace(/\s+/g, " ");
    if (!normalized) { setNameError("Enter a client name."); return; }
    if (normalized.length > 200) { setNameError("Client names must be 200 characters or fewer."); return; }
    const generation = sessionGeneration.current;
    setSaving(true); setError(""); setNotice(""); setNameError("");
    try {
      await financeApi.createClient(session, normalized);
      if (generation !== sessionGeneration.current) return;
      setDraftName("");
      setShowCreate(false);
      setStatus("active");
      setSearch("");
      setOffset(0);
      setRefreshKey(value => value + 1);
      setNotice("Client workspace created and recorded in the audit history.");
    } catch (caught) {
      if (generation === sessionGeneration.current) setError(caught instanceof Error ? caught.message : "Client workspace could not be created.");
    } finally {
      if (generation === sessionGeneration.current) setSaving(false);
    }
  };

  const archive = async (client: ApiClient) => {
    const generation = sessionGeneration.current;
    setSaving(true); setError(""); setNotice("");
    try {
      const updated = await financeApi.archiveClient(session, client.id);
      if (generation !== sessionGeneration.current) return;
      setItems(current => current.filter(item => item.id !== updated.id));
      setTotalCount(current => Math.max(0, current - 1));
      setArchiveCandidate(null);
      setNotice(`“${updated.display_name}” archived. The change is recorded in the audit history.`);
    } catch (caught) {
      if (generation === sessionGeneration.current) setError(caught instanceof Error ? caught.message : "Client workspace could not be archived.");
    } finally {
      if (generation === sessionGeneration.current) setSaving(false);
    }
  };

  const from = totalCount === 0 ? 0 : offset + 1;
  const to = Math.min(offset + items.length, totalCount);

  return <section className="panel full-panel persistent-clients">
    <div className="panel-heading">
      <div><h3>Client workspaces</h3><p>Organization-scoped records saved in Finance Helper</p></div>
      <div className="persistent-client-actions">
        <button className="text-action" type="button" onClick={() => setRefreshKey(value => value + 1)} disabled={loading}><RefreshCw size={14}/> Refresh</button>
        {canManage && <button className="button button-primary" type="button" onClick={() => { setShowCreate(value => !value); setNameError(""); }}><Plus size={15}/> Add client</button>}
      </div>
    </div>

    {showCreate && canManage && <form className="client-create-form" onSubmit={create}>
      <label htmlFor="new-client-name">Client / business name</label>
      <div className="client-create-controls">
        <input id="new-client-name" maxLength={200} value={draftName} onChange={event => { setDraftName(event.target.value); setNameError(""); }} placeholder="Enter client name" autoComplete="off"/>
        <button className="button button-primary" type="submit" disabled={saving || !draftName.trim()}>{saving ? <LoaderCircle size={14} className="spin-icon"/> : <Plus size={14}/>} Create workspace</button>
        <button className="icon-button" type="button" aria-label="Cancel client creation" onClick={() => { setShowCreate(false); setDraftName(""); setNameError(""); }}><X size={16}/></button>
      </div>
      {nameError && <p className="client-field-error" role="alert">{nameError}</p>}
      <p className="settings-preview-note">Only the client name is collected here. GSTIN and taxpayer details are not part of this development workflow.</p>
    </form>}

    <div className="client-workspace-summary"><div><strong>{totalCount.toLocaleString("en-IN")}</strong><span>{status === "all" ? "matching client records" : `${status} client records`}</span></div><small>Page size {PAGE_SIZE} · server-filtered</small></div>

    <div className="toolbar persistent-client-toolbar">
      <label className="search-box"><Search size={15}/><input aria-label="Search client workspaces" value={search} onChange={event => { setSearch(event.target.value); setOffset(0); }} placeholder="Search client names"/></label>
      <label className="filter-select-label"><span className="sr-only">Client status</span><select className="filter-select" aria-label="Filter client workspaces by status" value={status} onChange={event => { setStatus(event.target.value as typeof status); setOffset(0); }}><option value="active">Active</option><option value="archived">Archived</option><option value="all">All statuses</option></select></label>
      <span className="demo-tag-inline">SAVED · TENANT-SCOPED</span>
      {search && <button className="text-action" type="button" onClick={() => { setSearch(""); setOffset(0); }}>Clear search</button>}
    </div>

    {error && <div className="import-error client-error" role="alert"><AlertCircle size={16}/><span>{error}</span><button type="button" className="button button-secondary" onClick={() => setRefreshKey(value => value + 1)} disabled={loading}>Retry</button></div>}
    {notice && <div className="persistent-success" role="status"><CheckCircle2 size={16}/>{notice}</div>}

    <div className="table-wrap">
      <table>
        <thead><tr><th>CLIENT</th><th>STATUS</th><th>CREATED</th>{canManage && <th>ACTIONS</th>}</tr></thead>
        <tbody>
          {loading && <tr><td colSpan={canManage ? 4 : 3} className="muted-cell"><LoaderCircle className="spin-icon" size={14}/> Loading client workspaces…</td></tr>}
          {!loading && items.map(client => <tr key={client.id}>
            <td><div className="client-cell"><div className="client-avatar lavender">{initials(client.display_name)}</div><div><strong>{client.display_name}</strong><small>{client.id.slice(0, 8)}…</small></div></div></td>
            <td><span className={`status ${client.status === "active" ? "green" : "blue"}`}><i/>{client.status === "active" ? "Active" : "Archived"}</span></td>
            <td>{formatDate(client.created_at)}</td>
            {canManage && <td>{client.status === "active" ? (archiveCandidate === client.id ? <div className="client-archive-confirm"><button className="client-archive-button confirm" type="button" disabled={saving} onClick={() => void archive(client)}>{saving ? <LoaderCircle size={13} className="spin-icon"/> : <CheckCircle2 size={13}/>} Confirm</button><button className="client-cancel-archive" type="button" disabled={saving} onClick={() => setArchiveCandidate(null)}>Cancel</button></div> : <button className="client-archive-button" type="button" disabled={saving} onClick={() => setArchiveCandidate(client.id)}><Archive size={13}/> Archive</button>) : <span className="muted-cell">—</span>}</td>}
          </tr>)}
          {!loading && items.length === 0 && <tr><td colSpan={canManage ? 4 : 3} className="client-empty-state"><BriefcaseBusiness size={22}/><strong>{search ? "No matching clients" : status === "archived" ? "No archived clients" : "No client workspaces yet"}</strong><span>{search ? "Try another client name or clear your search." : canManage ? "Create the first client workspace to begin organizing work." : "An organization admin can create client workspaces."}</span></td></tr>}
        </tbody>
      </table>
    </div>

    <div className="client-pagination">
      <span>{totalCount === 0 ? "No records" : `Showing ${from}–${to} of ${totalCount}`}</span>
      <div><button type="button" className="button button-secondary" disabled={loading || offset === 0} onClick={() => setOffset(value => Math.max(0, value - PAGE_SIZE))}><ChevronLeft size={14}/> Previous</button><button type="button" className="button button-secondary" disabled={loading || offset + PAGE_SIZE >= totalCount || offset + PAGE_SIZE > 10_000} onClick={() => setOffset(value => value + PAGE_SIZE)}>Next <ChevronRight size={14}/></button></div>
    </div>
    <p className="settings-preview-note">Client creation and archival require the server-side clients.manage permission. All changes are tenant-scoped and audit logged. This API remains development-only; use synthetic records only.</p>
  </section>;
}
