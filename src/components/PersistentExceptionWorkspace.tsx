import { useEffect, useMemo, useRef, useState } from "react";
import { financeApi, type ApiSession, type ApiOrganizationMember, type ApiExceptionAssignment } from "../api/financeApi";
import { AlertCircle, CheckCircle2, Clock3, LoaderCircle, RefreshCw, Send, ShieldAlert } from "lucide-react";

type CaseItem = {
  id: string; client_id: string; client_name: string; reconciliation_run_id: string;
  case_key: string; status: "open" | "in_review" | "resolved" | "dismissed";
  created_at: string; difference_summary: {
    match_key?: { supplier_gstin?: string; document_type?: string; invoice_number?: string };
    differences?: { field: string; gstr2b_value: string; purchase_value: string }[];
    explanation?: string;
  } | null;
};
type CommentItem = { id: string; author_user_id: string; body: string; created_at: string };
type AuditItem = { id: string; event_type: string; entity_type: string; entity_id: string; event_data: Record<string, unknown>; occurred_at: string };

const MAX_CASE_OFFSET = 10_000;

const statusLabel: Record<CaseItem["status"], string> = {
  open: "Open", in_review: "In review", resolved: "Resolved", dismissed: "Dismissed"
};
const statusTone = (value: CaseItem["status"]) => value === "resolved" ? "green" : value === "dismissed" ? "muted" : value === "in_review" ? "amber" : "red";

export function PersistentExceptionWorkspace({ session, search, onSearch }: {
  session: ApiSession; search: string; onSearch: (value: string) => void;
}) {
  const [items, setItems] = useState<CaseItem[]>([]);
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [audit, setAudit] = useState<AuditItem[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [draft, setDraft] = useState("");
  const [assigneeId, setAssigneeId] = useState("");
  const [assignments, setAssignments] = useState<ApiExceptionAssignment[]>([]);
  const [assignmentTotalCount, setAssignmentTotalCount] = useState(0);
  const [assignmentOffset, setAssignmentOffset] = useState(0);
  const [assignmentLoading, setAssignmentLoading] = useState(false);
  const [members, setMembers] = useState<ApiOrganizationMember[]>([]);
  const [membersLoading, setMembersLoading] = useState(false);
  const [memberDirectoryError, setMemberDirectoryError] = useState("");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [auditError, setAuditError] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | CaseItem["status"]>("all");
  const requestSequence = useRef(0);
  const detailRequestSequence = useRef(0);

  const visible = useMemo(() => items.filter(item => {
    const key = item.difference_summary?.match_key;
    const matchesSearch = [item.id, item.client_name, key?.invoice_number, key?.supplier_gstin, item.case_key]
      .some(value => String(value || "").toLowerCase().includes(search.toLowerCase()));
    return matchesSearch && (statusFilter === "all" || item.status === statusFilter);
  }), [items, search, statusFilter]);
  const selected = visible.find(item => item.id === selectedId) || visible[0] || null;
  const loadedCounts = useMemo(() => ({
    all: items.length,
    open: items.filter(item => item.status === "open").length,
    in_review: items.filter(item => item.status === "in_review").length,
    resolved: items.filter(item => item.status === "resolved").length,
    dismissed: items.filter(item => item.status === "dismissed").length
  }), [items]);

  const load = async (nextOffset = 0, append = false) => {
    const requestId = ++requestSequence.current;
    setLoading(true); setError("");
    if (nextOffset === 0) setAuditError("");
    try {
      const cases = await financeApi.listExceptions(session, { limit: 50, offset: nextOffset });
      if (requestId !== requestSequence.current) return;
      setItems(current => append ? [...current, ...cases.items] : cases.items);
      setHasMore(cases.items.length === 50 && nextOffset + cases.items.length <= MAX_CASE_OFFSET);
      setOffset(nextOffset + cases.items.length);
      if (!append) setSelectedId(current => current && cases.items.some(item => item.id === current) ? current : (cases.items[0]?.id || ""));
      if (nextOffset === 0) {
        try {
          const events = await financeApi.listAuditEvents(session, { entityType: "exception_case", limit: 30 });
          if (requestId === requestSequence.current) setAudit(events.items);
        } catch (caught) {
          if (requestId === requestSequence.current) setAuditError(caught instanceof Error ? caught.message : "Audit history is unavailable.");
        }
      }
    } catch (caught) {
      if (requestId === requestSequence.current) setError(caught instanceof Error ? caught.message : "Could not load the exception queue.");
    } finally {
      if (requestId === requestSequence.current) setLoading(false);
    }
  };

  useEffect(() => {
    setItems([]); setComments([]); setAudit([]); setAssignments([]); setSelectedId(""); setOffset(0); setHasMore(false);
    setSaving(false); setNotice(""); setError(""); setDraft(""); setAssigneeId(""); setDetailLoading(false);
    void load(0, false);
    return () => { requestSequence.current += 1; };
  }, [session.accessToken, session.organizationId]);
  useEffect(() => {
    let active = true;
    setMembers([]);
    setAssigneeId("");
    setMemberDirectoryError("");
    setMembersLoading(true);
    financeApi.listOrganizationMembers(session.accessToken, session.organizationId)
      .then(result => { if (active) setMembers(result.items); })
      .catch(caught => {
        if (!active) return;
        const message = caught instanceof Error ? caught.message : "Member directory is unavailable.";
        setMemberDirectoryError(message);
      })
      .finally(() => { if (active) setMembersLoading(false); });
    return () => { active = false; };
  }, [session.accessToken, session.organizationId]);


  useEffect(() => {
    detailRequestSequence.current += 1;
    setSaving(false);
    if (!selected) {
      setComments([]);
      setAssignments([]);
      setAssignmentTotalCount(0);
      setAssignmentOffset(0);
      setAssignmentLoading(false);
      return;
    }
    let active = true;
    setComments([]);
    setAssignments([]);
    setAssignmentTotalCount(0);
    setAssignmentOffset(0);
    setDetailLoading(true);
    setAssignmentLoading(true);
    financeApi.listExceptionComments(session, selected.id)
      .then(result => { if (active) setComments(result.items); })
      .catch(caught => { if (active) setError(caught instanceof Error ? caught.message : "Could not load comments."); })
      .finally(() => { if (active) setDetailLoading(false); });
    financeApi.listExceptionAssignments(session, selected.id)
      .then(result => {
        if (!active) return;
        setAssignments(result.items);
        setAssignmentTotalCount(result.total_count);
        setAssignmentOffset(result.items.length);
      })
      .catch(caught => { if (active) setError(caught instanceof Error ? caught.message : "Assignment history is unavailable."); })
      .finally(() => { if (active) setAssignmentLoading(false); });
    return () => { active = false; };
  }, [selected?.id, session.accessToken, session.organizationId]);

  const refresh = async () => { setNotice(""); await load(0, false); };
  const changeStatus = async (value: CaseItem["status"]) => {
    if (!selected) return;
    const requestId = requestSequence.current;
    const detailRequestId = detailRequestSequence.current;
    const selectedCaseId = selected.id;
    setSaving(true); setError(""); setNotice("");
    try {
      const updated = await financeApi.updateExceptionStatus(session, selectedCaseId, value);
      if (requestId !== requestSequence.current || detailRequestId !== detailRequestSequence.current) return;
      setItems(current => current.map(item => item.id === updated.id ? { ...item, status: updated.status } : item));
      setSaving(false);
      await load(0, false);
      if (requestSequence.current === requestId + 1 && detailRequestId === detailRequestSequence.current) setNotice("Status saved and recorded in the audit history.");
    } catch (caught) {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setError(caught instanceof Error ? caught.message : "Status update failed.");
    } finally {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setSaving(false);
    }
  };
  const addComment = async () => {
    if (!selected || !draft.trim()) return;
    const requestId = requestSequence.current;
    const detailRequestId = detailRequestSequence.current;
    const selectedCaseId = selected.id;
    setSaving(true); setError(""); setNotice("");
    try {
      const created = await financeApi.addExceptionComment(session, selectedCaseId, draft.trim());
      if (requestId !== requestSequence.current || detailRequestId !== detailRequestSequence.current) return;
      setComments(current => [...current, created]);
      setDraft("");
      const events = await financeApi.listAuditEvents(session, { entityType: "exception_case", limit: 30 });
      if (requestId !== requestSequence.current || detailRequestId !== detailRequestSequence.current) return;
      setAudit(events.items);
      setNotice("Comment saved and recorded in the audit history.");
    } catch (caught) {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setError(caught instanceof Error ? caught.message : "Comment could not be saved.");
    } finally {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setSaving(false);
    }
  };
  const assign = async () => {
    if (!selected || !assigneeId.trim()) return;
    const requestId = requestSequence.current;
    const detailRequestId = detailRequestSequence.current;
    const selectedCaseId = selected.id;
    setSaving(true); setError(""); setNotice("");
    try {
      await financeApi.assignException(session, selectedCaseId, assigneeId.trim());
      if (requestId !== requestSequence.current || detailRequestId !== detailRequestSequence.current) return;
      const [history, events] = await Promise.all([
        financeApi.listExceptionAssignments(session, selectedCaseId),
        financeApi.listAuditEvents(session, { entityType: "exception_case", limit: 30 })
      ]);
      if (requestId !== requestSequence.current || detailRequestId !== detailRequestSequence.current) return;
      setAssignments(history.items);
      setAssignmentTotalCount(history.total_count);
      setAssignmentOffset(history.items.length);
      setAudit(events.items);
      setAssigneeId("");
      setNotice("Assignment saved. The target must be an active member of this organization.");
    } catch (caught) {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setError(caught instanceof Error ? caught.message : "Assignment failed.");
    } finally {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setSaving(false);
    }
  };

  const revokeAssignment = async (assignmentId: string) => {
    if (!selected) return;
    const requestId = requestSequence.current;
    const detailRequestId = detailRequestSequence.current;
    const selectedCaseId = selected.id;
    setSaving(true); setError(""); setNotice("");
    try {
      await financeApi.revokeExceptionAssignment(session, selectedCaseId, assignmentId);
      if (requestId !== requestSequence.current || detailRequestId !== detailRequestSequence.current) return;
      const [history, events] = await Promise.all([
        financeApi.listExceptionAssignments(session, selectedCaseId),
        financeApi.listAuditEvents(session, { entityType: "exception_case", limit: 30 })
      ]);
      if (requestId !== requestSequence.current || detailRequestId !== detailRequestSequence.current) return;
      setAssignments(history.items);
      setAssignmentTotalCount(history.total_count);
      setAssignmentOffset(history.items.length);
      setAudit(events.items);
      setNotice("Assignment revoked and recorded in the audit history.");
    } catch (caught) {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setError(caught instanceof Error ? caught.message : "Assignment could not be revoked.");
    } finally {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setSaving(false);
    }
  };

  const loadMoreAssignments = async () => {
    if (!selected || assignmentLoading || assignments.length >= assignmentTotalCount) return;
    const requestId = requestSequence.current;
    const detailRequestId = detailRequestSequence.current;
    const selectedCaseId = selected.id;
    const nextOffset = assignmentOffset;
    setAssignmentLoading(true);
    try {
      const history = await financeApi.listExceptionAssignments(session, selectedCaseId, { limit: 50, offset: nextOffset });
      if (requestId !== requestSequence.current || detailRequestId !== detailRequestSequence.current) return;
      setAssignments(current => [...current, ...history.items.filter(item => !current.some(existing => existing.id === item.id))]);
      setAssignmentTotalCount(history.total_count);
      setAssignmentOffset(nextOffset + history.items.length);
    } catch (caught) {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) {
        setError(caught instanceof Error ? caught.message : "Older assignment history could not be loaded.");
      }
    } finally {
      if (requestId === requestSequence.current && detailRequestId === detailRequestSequence.current) setAssignmentLoading(false);
    }
  };

  return <div className="exception-workspace">
    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Saved exception queue</h3><p>Tenant-scoped cases generated from saved reconciliation runs</p></div><button className="text-action" type="button" onClick={refresh} disabled={loading}><RefreshCw size={14} className={loading ? "spin-icon" : ""}/> {loading ? "Refreshing…" : "Refresh queue"}</button></div>
      <div className="toolbar"><div className="search-box"><input aria-label="Search exceptions" value={search} onChange={event => onSearch(event.target.value)} placeholder="Search client, invoice or GSTIN"/></div>{search && <button className="text-action" type="button" onClick={() => onSearch("")}>Clear search</button>}<span className="demo-tag-inline">SERVER-BACKED · DEV POC</span></div>
      <div className="exception-filter-row" aria-label="Filter loaded exception cases">{(["all", "open", "in_review", "resolved", "dismissed"] as const).map(value => <button key={value} type="button" className={statusFilter === value ? "exception-filter active" : "exception-filter"} aria-pressed={statusFilter === value} onClick={() => setStatusFilter(value)}><span>{value === "all" ? "All loaded" : statusLabel[value]}</span><b>{loadedCounts[value]}</b></button>)}</div>
      {error && <div className="import-error exception-error" role="alert"><AlertCircle size={16}/><span>{error}</span><button className="button button-secondary" type="button" onClick={refresh} disabled={loading}>Retry</button></div>}
      {notice && <div className="persistent-success" role="status"><CheckCircle2 size={16}/>{notice}</div>}
      <div className="exception-review-grid">
        <div className="exception-list">
          {loading && <p className="empty-search"><LoaderCircle className="spin-icon" size={15}/> Loading saved exceptions…</p>}
          {!loading && visible.map(item => {
            const key = item.difference_summary?.match_key;
            return <button type="button" key={item.id} className={`exception-select-row ${selected?.id === item.id ? "selected" : ""}`} onClick={() => setSelectedId(item.id)}>
              <div><strong>{key?.invoice_number || item.id.slice(0, 8)}</strong><small>{item.client_name} · {key?.supplier_gstin || "No supplier key"}</small><span>{item.difference_summary?.differences?.length ? item.difference_summary.differences.map(diff => diff.field).join(", ") : item.difference_summary?.explanation || "Review required"}</span></div>
              <span className={`status ${statusTone(item.status)}`}><i/>{statusLabel[item.status]}</span>
            </button>;
          })}
          {!loading && visible.length === 0 && <p className="empty-search">{items.length ? (search ? "No loaded cases match this search and status filter." : "No loaded cases match this status filter.") : "No saved exception cases yet. Run a persistent reconciliation to create cases."}{(search || statusFilter !== "all") && <button type="button" className="text-action" onClick={() => { onSearch(""); setStatusFilter("all"); }}>Clear filters</button>}</p>}
          {hasMore && <button className="button button-secondary" type="button" disabled={loading} onClick={() => void load(offset, true)}>Load more cases</button>}
        </div>
        {selected && <div className="exception-detail">
          <div className="detail-kicker">SAVED EXCEPTION · {selected.id.slice(0, 8)}</div>
          <h3>{selected.difference_summary?.match_key?.invoice_number || "Exception case"}</h3>
          <p>{selected.client_name} · {selected.difference_summary?.match_key?.supplier_gstin || "Supplier not available"}</p>
          <div className="detail-fact"><span>Detected</span><strong>{new Date(selected.created_at).toLocaleString("en-IN")}</strong></div>
          <div className="detail-fact"><span>Reconciliation run</span><strong>{selected.reconciliation_run_id.slice(0, 8)}</strong></div>
          <div className="detail-fact"><span>Review explanation</span><strong>{selected.difference_summary?.explanation || "No explanation stored."}</strong></div>
          {(selected.difference_summary?.differences || []).map(diff => <div className="detail-fact" key={diff.field}><span>{diff.field}</span><strong>GSTR-2B: {diff.gstr2b_value} · Purchase: {diff.purchase_value}</strong></div>)}
          <label className="detail-label" htmlFor="saved-exception-status">Review status</label>
          <select id="saved-exception-status" value={selected.status} disabled={saving} onChange={event => void changeStatus(event.target.value as CaseItem["status"])}>
            <option value="open">Open</option><option value="in_review">In review</option><option value="resolved">Resolved</option><option value="dismissed">Dismissed</option>
          </select>
          <div className="notes-heading">Saved comments <span>{comments.length}</span></div>
          {detailLoading && <p className="settings-preview-note">Loading comments…</p>}
          {comments.map(comment => <div className="review-note" key={comment.id}>{comment.body}<small>{new Date(comment.created_at).toLocaleString("en-IN")}</small></div>)}
          <textarea aria-label="Review note" value={draft} onChange={event => setDraft(event.target.value)} placeholder="Add a review comment…" rows={3} maxLength={4000}/>
          <button className="button button-primary add-note-button" type="button" onClick={() => void addComment()} disabled={saving || !draft.trim()}><Send size={14}/> Save comment</button>
          <div className="notes-heading">Assign to organization member</div>
          {membersLoading && <p className="settings-preview-note">Loading active organization members…</p>}
          {memberDirectoryError && <p className="settings-preview-note" role="status">{memberDirectoryError}</p>}
          {!membersLoading && !memberDirectoryError && members.length > 0 && <>
            <select aria-label="Assign to member" value={assigneeId} onChange={event => setAssigneeId(event.target.value)}>
              <option value="">Select an active member</option>
              {members.map(member => <option key={member.user_id} value={member.user_id}>{member.label}</option>)}
            </select>
            <button className="button button-secondary add-note-button" type="button" onClick={() => void assign()} disabled={saving || !assigneeId}>Save assignment</button>
          </>}
          <div className="notes-heading">Assignment history <span>{assignments.length}</span></div>
          {assignmentLoading && <p className="settings-preview-note">Loading assignment history…</p>}
          {!assignmentLoading && assignments.length === 0 && <p className="settings-preview-note">No assignments have been recorded for this case.</p>}
          {assignments.map(assignment => <div className="review-note assignment-history-row" key={assignment.id}>
            <div><strong>{assignment.status === "active" ? "Active assignment" : "Revoked assignment"}</strong><small>Member · {assignment.assigned_user_id.slice(0, 8)} · Assigned {new Date(assignment.assigned_at).toLocaleString("en-IN")}</small>
              {assignment.revoked_at && <small>Revoked {new Date(assignment.revoked_at).toLocaleString("en-IN")}</small>}
            </div>
            {assignment.status === "active" && <button className="text-action" type="button" onClick={() => void revokeAssignment(assignment.id)} disabled={saving}>Revoke</button>}
          </div>)}
          {assignments.length < assignmentTotalCount && <button className="button button-secondary add-note-button" type="button" onClick={() => void loadMoreAssignments()} disabled={assignmentLoading}>{assignmentLoading ? "Loading older assignments…" : "Load older assignments"}</button>}
          {!membersLoading && !memberDirectoryError && members.length === 0 && <p className="settings-preview-note">No active members are available for assignment.</p>}
          <p className="settings-preview-note">The directory is restricted to organization owners/admins. Member names and email addresses are not present in the current account schema, so this picker uses verified role labels and shortened internal IDs. The server rechecks active membership when saving.</p>
        </div>}
      </div>
    </section>
    <section className="panel full-panel audit-panel">
      <div className="panel-heading"><div><h3><Clock3 size={17}/> Exception audit history</h3><p>Read-only activity from the authorized organization</p></div><span className="demo-tag-inline">APPEND-ONLY</span></div>
      {auditError && <div className="import-error exception-error" role="alert"><AlertCircle size={15}/><span>Queue is available, but audit history could not load: {auditError}</span><button className="button button-secondary" type="button" onClick={refresh} disabled={loading}>Retry</button></div>}
      {audit.length ? <div className="table-wrap"><table><thead><tr><th>EVENT</th><th>CASE</th><th>WHEN</th><th>DETAIL</th></tr></thead><tbody>{audit.map(event => <tr key={event.id}><td>{event.event_type.replaceAll(".", " ")}</td><td>{event.entity_id.slice(0, 8)}</td><td>{new Date(event.occurred_at).toLocaleString("en-IN")}</td><td>{Object.keys(event.event_data || {}).join(", ") || "—"}</td></tr>)}</tbody></table></div> : <p className="empty-search">No audit events are available for this organization yet.</p>}
    </section>
    <p className="settings-preview-note"><ShieldAlert size={14}/> Development-only POC. Use synthetic records only; production storage, member discovery and release safeguards are not enabled.</p>
  </div>;
}
