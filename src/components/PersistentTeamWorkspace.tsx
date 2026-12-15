import { useEffect, useMemo, useState } from "react";
import { RefreshCw, Search, ShieldCheck, Users } from "lucide-react";
import { financeApi, type ApiOrganizationMember, type ApiSession } from "../api/financeApi";

const roles = ["owner", "admin", "reviewer", "preparer", "viewer"] as const;
type RoleFilter = "all" | typeof roles[number];

export function PersistentTeamWorkspace({ session, canView }: { session: ApiSession; canView: boolean }) {
  const [members, setMembers] = useState<ApiOrganizationMember[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState<RoleFilter>("all");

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
        const validItems = Array.isArray(result?.items) && result.items.every(member =>
          member !== null
          && typeof member === "object"
          && typeof member.user_id === "string"
          && member.user_id.length > 0
          && typeof member.label === "string"
          && typeof member.role === "string"
          && roles.includes(member.role as typeof roles[number])
        );
        if (!validItems) throw new Error("The organization directory returned an invalid response. Refresh to try again.");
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

  const visibleMembers = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return members.filter(member => {
      const matchesRole = roleFilter === "all" || member.role === roleFilter;
      const searchable = `${member.label} ${member.role} ${member.user_id}`.toLocaleLowerCase();
      return matchesRole && (!query || searchable.includes(query));
    });
  }, [members, roleFilter, search]);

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
      {!busy && !error && members.length > 0 && <div className="toolbar" aria-label="Filter organization members">
        <label className="search-box"><Search size={16}/><input aria-label="Search team members" type="search" value={search} onChange={event => setSearch(event.target.value)} placeholder="Search member, role or ID"/></label>
        <label className="filter-select-label"><span>Role</span><select className="filter-select" aria-label="Filter members by role" value={roleFilter} onChange={event => setRoleFilter(event.target.value as RoleFilter)}>
          <option value="all">All roles</option>
          {roles.map(role => <option key={role} value={role}>{role[0].toUpperCase() + role.slice(1)}</option>)}
        </select></label>
      </div>}
      {busy && <p className="persistent-hint" role="status">Loading organization members…</p>}
      {error && <div className="import-error" role="alert">{error} <button className="button button-secondary" type="button" onClick={() => setRefreshKey(value => value + 1)} disabled={busy}>Try again</button></div>}
      {!busy && !error && members.length === 0 && <p className="persistent-hint">No directory members were returned for this organization.</p>}
      {!busy && !error && members.length > 0 && <>
        <p className="persistent-hint" role="status">Showing {visibleMembers.length} of {members.length} members</p>
        {visibleMembers.length > 0
          ? <div className="team-grid">{visibleMembers.map(member => <div className="team-member" key={member.user_id}>
              <div className="team-avatar lavender">{member.role.slice(0, 2).toUpperCase()}</div>
              <div><strong>{member.label}</strong><span>{member.role}</span></div>
              <span className="member-status">Verified directory</span>
            </div>)}</div>
          : <p className="persistent-hint">No members match the current search and role filter. Clear the search or choose All roles.</p>}
      </>}
      <p className="settings-preview-note">Read-only directory. Invitations, role changes and membership lifecycle administration are not available in this development POC.</p>
    </section>
  </div>;
}
