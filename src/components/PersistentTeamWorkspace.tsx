import { useEffect, useState } from "react";
import { RefreshCw, ShieldCheck, Users } from "lucide-react";
import { financeApi, type ApiOrganizationMember, type ApiSession } from "../api/financeApi";

export function PersistentTeamWorkspace({ session, canView }: { session: ApiSession; canView: boolean }) {
  const [members, setMembers] = useState<ApiOrganizationMember[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let active = true;
    if (!canView) {
      setMembers([]);
      setError("");
      setBusy(false);
      return () => { active = false; };
    }
    setMembers([]);
    setBusy(true);
    setError("");
    financeApi.listOrganizationMembers(session.accessToken, session.organizationId)
      .then(result => {
        if (active) setMembers(result.items);
      })
      .catch(caught => {
        if (!active) return;
        setMembers([]);
        setError(caught instanceof Error ? caught.message : "The organization directory could not be loaded.");
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => { active = false; };
  }, [session.accessToken, session.organizationId, canView, refreshKey]);

  if (!canView) {
    return <section className="panel full-panel placeholder-panel">
      <div className="placeholder-icon"><ShieldCheck size={22}/></div>
      <h3>Team directory access is restricted</h3>
      <p>Only organization owners and administrators can view the member directory. Your current workspace permissions remain unchanged.</p>
    </section>;
  }

  return <div className="workflow-page">
    <section className="panel full-panel">
      <div className="panel-heading">
        <div><h3><Users size={17}/> Organization team</h3><p>Members returned by the authenticated organization directory API.</p></div>
        <button className="button button-secondary" type="button" onClick={() => setRefreshKey(value => value + 1)} disabled={busy}>
          <RefreshCw size={15} className={busy ? "spin-icon" : ""}/> Refresh
        </button>
      </div>
      <div className="import-safety-note"><ShieldCheck size={16}/><span>Member visibility is enforced by the server. This screen does not grant, change or infer permissions.</span></div>
      {busy && <p className="persistent-hint" role="status">Loading organization members…</p>}
      {error && <div className="import-error" role="alert">{error}</div>}
      {!busy && !error && members.length === 0 && <p className="persistent-hint">No directory members were returned for this organization.</p>}
      {!busy && !error && members.length > 0 && <div className="team-grid">
        {members.map(member => <div className="team-member" key={member.user_id}>
          <div className="team-avatar lavender">{member.role.slice(0, 2).toUpperCase()}</div>
          <div><strong>{member.label}</strong><span>{member.role}</span></div>
          <span className="member-status">Verified directory</span>
        </div>)}
      </div>}
      <p className="settings-preview-note">Read-only directory. Invitations, role changes and membership lifecycle administration are not available in this development POC.</p>
    </section>
  </div>;
}
