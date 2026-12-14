import { useEffect, useState, type ReactNode } from "react";
import { loadWorkspacePreferences, saveWorkspacePreferences } from "./utils/workspacePreferences";
import { PersistentTeamWorkspace } from "./components/PersistentTeamWorkspace";
import { ReconciliationWorkspace, type ReconciliationResult } from "./components/ReconciliationWorkspace";
import { downloadCsvFile } from "./utils/downloadCsv";
import { DEFAULT_PRACTICE_MONTH, PRACTICE_MONTHS } from "./utils/practiceMonths";
import { FinanceAuthControls, useFinanceAuth } from "./auth/FinanceAuthProvider";
import { PersistentExceptionWorkspace } from "./components/PersistentExceptionWorkspace";
import { PersistentClientWorkspace } from "./components/PersistentClientWorkspace";
import { PersistentReportsWorkspace } from "./components/PersistentReportsWorkspace";
import { PersistentOverviewWorkspace } from "./components/PersistentOverviewWorkspace";
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Bell, BriefcaseBusiness,
  Check, ChevronDown, CircleHelp, FileSpreadsheet, Filter, Home,
  LayoutGrid, Menu, Plus, Search, Settings, ShieldCheck,
  Users, X, Download, ClipboardList, UserPlus
} from "lucide-react";

type Section = "Overview" | "Clients" | "Reconciliation" | "Exceptions" | "Reports" | "Team" | "Settings";

const navigation: { label: Section; icon: typeof Home }[] = [
  { label: "Overview", icon: Home },
  { label: "Clients", icon: BriefcaseBusiness },
  { label: "Reconciliation", icon: FileSpreadsheet },
  { label: "Exceptions", icon: Activity },
  { label: "Reports", icon: LayoutGrid },
  { label: "Team", icon: Users }
];

const clients = [
  { name: "Aarav Industries Pvt. Ltd.", initials: "AI", color: "lavender", gstin: "18AABCA1234F1Z5", period: "Nov 2026", status: "In review", matched: "92%", count: "248" },
  { name: "Northstar Traders", initials: "NT", color: "mint", gstin: "18AACCN5678G1Z2", period: "Nov 2026", status: "Completed", matched: "97%", count: "186" },
  { name: "Mehta Retail Group", initials: "MR", color: "peach", gstin: "18AADCM9012H1Z8", period: "Nov 2026", status: "Needs attention", matched: "81%", count: "312" },
  { name: "Bluepeak Technologies", initials: "BT", color: "blue", gstin: "18AAFCB3456J1Z4", period: "Oct 2026", status: "Completed", matched: "95%", count: "124" }
];



const exceptions = [
  { id: "EX-2048", client: "Aarav Industries", invoice: "INV-2026-0842", issue: "Taxable value differs", amount: "₹18,400", status: "Needs review", tone: "amber" },
  { id: "EX-2047", client: "Mehta Retail Group", invoice: "MR/1198/26", issue: "Missing in GSTR-2B", amount: "₹42,750", status: "Open", tone: "red" },
  { id: "EX-2046", client: "Aarav Industries", invoice: "AI/26-27/031", issue: "Possible duplicate", amount: "₹8,200", status: "Assigned", tone: "blue" },
  { id: "EX-2045", client: "Bluepeak Technologies", invoice: "BT-7781", issue: "Invoice date differs", amount: "₹12,600", status: "Open", tone: "red" }
];

function App() {
  const { accessToken, organizationId, organizations } = useFinanceAuth();
  const activeOrganization = organizations.find(item => item.id === organizationId);
  const canManageClients = activeOrganization?.role === "owner" || activeOrganization?.role === "admin";
  const [section, setSection] = useState<Section>("Overview");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [selectedPracticeMonth, setSelectedPracticeMonth] = useState(DEFAULT_PRACTICE_MONTH);
  const [clientSearch, setClientSearch] = useState("");
  const [exceptionSearch, setExceptionSearch] = useState("");
  const [clientStatusFilter, setClientStatusFilter] = useState("All statuses");
  const [showNotice, setShowNotice] = useState(true);
  const [compactDensity, setCompactDensity] = useState(() => loadWorkspacePreferences().compactDensity);
  const [exceptionAlerts, setExceptionAlerts] = useState(() => loadWorkspacePreferences().exceptionAlerts);
  const [dailySummary, setDailySummary] = useState(() => loadWorkspacePreferences().dailySummary);

  useEffect(() => {
    saveWorkspacePreferences({ compactDensity, exceptionAlerts, dailySummary });
  }, [compactDensity, exceptionAlerts, dailySummary]);
  const [liveResult, setLiveResult] = useState<ReconciliationResult | null>(null);
  const [exceptionStatuses, setExceptionStatuses] = useState<Record<string,string>>({});
  const [exceptionNotes, setExceptionNotes] = useState<Record<string,string[]>>({});
  const [teamAssignments, setTeamAssignments] = useState<Record<string,string>>({});

  const handleLiveResult = (result: ReconciliationResult | null) => {
    setLiveResult(result);
    setExceptionStatuses({});
    setExceptionNotes({});
    setTeamAssignments({});
  };

  const reviewItems = liveResult
    ? liveResult.results.filter(item => item.category !== "exact_match").map((item, index) => ({
        id: "EX-" + String(index + 1).padStart(4, "0"),
        client: "Latest CSV preview",
        invoice: item.match_key.invoice_number,
        issue: item.category === "partial_match" ? "Field differences"
          : item.category === "duplicate_candidate" ? "Duplicate candidate"
          : item.category === "missing_in_purchase_register" ? "Missing in purchase register"
          : "Missing in GSTR-2B",
        amount: "—",
        detail: item.differences.length
          ? item.differences.map(diff => diff.field + ": GSTR-2B " + diff.gstr2b_value + " / Purchase " + diff.purchase_value).join("; ")
          : item.explanation,
        status: item.category === "partial_match" || item.category === "duplicate_candidate" ? "Needs review" : "Open",
        tone: item.category === "partial_match" || item.category === "duplicate_candidate" ? "amber" : "red"
      }))
    : exceptions;

  const go = (item: Section) => { setSection(item); setMobileOpen(false); };
  const todayLabel = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(new Date()).toUpperCase();

  return (
    <div className={`app-shell ${compactDensity ? "compact-density" : ""}`}>
      <a className="skip-link" href="#workspace-content">Skip to main content</a>
      {mobileOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
      <aside id="workspace-navigation" className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark"><span>F</span></div>
          <div><strong>finance<span>helper</span></strong><small>RECONCILIATION WORKSPACE</small></div>
          <button className="icon-button close-nav" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={18}/></button>
        </div>

        <div className="workspace-switch" aria-label={activeOrganization ? `Current workspace: ${activeOrganization.name}` : "No workspace selected"} title="Use the workspace selector in the top bar to change organizations.">
          <div className="workspace-avatar">{activeOrganization?.name.split(/\s+/).slice(0,2).map(part=>part[0]).join("").toUpperCase() || "FH"}</div>
          <div className="workspace-copy"><strong>{activeOrganization?.name || "No workspace selected"}</strong><span>{activeOrganization ? `${activeOrganization.role} · authenticated` : accessToken ? "Select an organization above" : "Demo workspace"}</span></div>
          <ChevronDown size={15} />
        </div>

        <div className="nav-label">WORKSPACE</div>
        <nav className="main-nav" aria-label="Workspace navigation">
          {navigation.map(({ label, icon: Icon }) => (
            <button key={label} className={`nav-item ${section === label ? "active" : ""}`} aria-current={section === label ? "page" : undefined} onClick={() => go(label)}>
              <Icon size={18} strokeWidth={1.8}/><span>{label}</span>
              {label === "Exceptions" && <span className="nav-count">{liveResult ? reviewItems.length : 12}</span>}
            </button>
          ))}
        </nav>
        <div className="nav-label tools-label">PREFERENCES</div>
        <button className={`nav-item ${section === "Settings" ? "active" : ""}`} aria-current={section === "Settings" ? "page" : undefined} onClick={() => go("Settings")}><Settings size={18}/><span>Settings</span></button>
        <div className="sidebar-bottom">
          <div className="help-card"><div className="help-icon"><CircleHelp size={17}/></div><strong>Data safety notice</strong><p>Show or hide the reminder about using synthetic data only.</p><button type="button" onClick={() => setShowNotice(current => !current)} aria-expanded={showNotice}>{showNotice ? "Hide safety notice" : "Show safety notice"} <ArrowRight size={13}/></button></div>
          <div className="profile-row"><div className="profile-avatar">FH</div><div className="profile-copy"><strong>{accessToken ? "Signed-in account" : "Demo user"}</strong><span>{accessToken ? activeOrganization?.role || "Choose workspace" : "Practice admin"}</span></div>{!accessToken && <span className="profile-demo-label">DEMO</span>}</div>
        </div>
      </aside>

      <main id="workspace-content" className="main-area" tabIndex={-1}>
        <header className="topbar">
          <div className="topbar-left"><button className="icon-button mobile-menu" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu size={20}/></button><div className="breadcrumb">Workspace <span>/</span> <strong>{section}</strong></div></div>
          <div className="topbar-actions"><FinanceAuthControls/><div className="demo-pill"><span/> {accessToken ? organizationId ? "WORKSPACE CONNECTED" : "SELECT WORKSPACE" : "DEMO WORKSPACE"}</div><div className="icon-button notification" aria-hidden="true" title="Notifications are not included in v0.1."><Bell size={18}/></div><div className="topbar-avatar">FH</div></div>
        </header>

        <div className="page-content">
          <div className="welcome-row">
            <div><div className="eyebrow">{todayLabel}</div><h1>{section === "Overview" ? "Good evening" : section}</h1><p className="page-subtitle">{section === "Overview" ? "Here's what's happening across your practice today." : section === "Clients" ? "Manage client workspaces and their reconciliation activity." : section === "Exceptions" ? "Review differences and keep every item moving." : section === "Reconciliation" ? "Validate standard CSV files, compare records and review differences." : section === "Reports" ? "Review saved reconciliation runs and export workpapers." : section === "Team" ? "Review team workspace access and member activity." : "Manage workspace display, notifications and access preferences."}</p></div>
            <div className="welcome-actions" aria-label={`${section} quick actions`}>
              {section === "Overview" && <>
                <button className="button button-secondary" type="button" onClick={() => go("Clients")}><BriefcaseBusiness size={16}/> View clients</button>
                <button className="button button-primary" type="button" onClick={() => go("Reconciliation")}><FileSpreadsheet size={16}/> New reconciliation</button>
              </>}
              {section === "Clients" && <>
                <button className="button button-secondary" type="button" onClick={() => go("Overview")}><Home size={16}/> Overview</button>
                <button className="button button-primary" type="button" onClick={() => go("Reconciliation")}><FileSpreadsheet size={16}/> New reconciliation</button>
              </>}
              {section === "Reconciliation" && <>
                <button className="button button-secondary" type="button" onClick={() => go("Clients")}><BriefcaseBusiness size={16}/> View clients</button>
                <button className="button button-primary" type="button" onClick={() => go("Reports")}><ClipboardList size={16}/> View reports</button>
              </>}
              {section === "Exceptions" && <>
                <button className="button button-secondary" type="button" onClick={() => go("Clients")}><BriefcaseBusiness size={16}/> View clients</button>
                <button className="button button-primary" type="button" onClick={() => go("Reconciliation")}><FileSpreadsheet size={16}/> New reconciliation</button>
              </>}
              {section === "Reports" && <>
                <button className="button button-secondary" type="button" onClick={() => go("Exceptions")}><Activity size={16}/> View exceptions</button>
                <button className="button button-primary" type="button" onClick={() => go("Reconciliation")}><FileSpreadsheet size={16}/> New reconciliation</button>
              </>}
              {(section === "Team" || section === "Settings") && <>
                <button className="button button-secondary" type="button" onClick={() => go("Overview")}><Home size={16}/> Overview</button>
                <button className="button button-primary" type="button" onClick={() => go("Clients")}><BriefcaseBusiness size={16}/> View clients</button>
              </>}
            </div>
          </div>

          {showNotice && <div className="notice"><div className="notice-icon"><ShieldCheck size={17}/></div><div><strong>{accessToken ? "Development workspace safety notice" : "You're exploring a demo workspace"}</strong><span>{accessToken ? "This is a development POC. Use synthetic data only; never upload real taxpayer records." : "Built-in records are synthetic. Upload synthetic CSV files only, never real taxpayer data."}</span></div><button aria-label="Dismiss notice" onClick={() => setShowNotice(false)}><X size={16}/></button></div>}

          {section === "Overview" && (accessToken && organizationId
            ? <PersistentOverviewWorkspace session={{ accessToken, organizationId }} onNavigate={go} selectedMonth={selectedPracticeMonth} onMonthChange={setSelectedPracticeMonth}/>
            : <>
              <div className="section-heading"><div><h2>Practice overview</h2><p>Illustrative demonstration snapshot</p></div><div className="period-tools"><label className="period-control" htmlFor="practice-overview-month"><span>Reporting month</span><select id="practice-overview-month" className="period-select" aria-label="Practice overview month" value={selectedPracticeMonth} onChange={event => setSelectedPracticeMonth(event.target.value)}>{PRACTICE_MONTHS.map(month => <option key={month.value} value={month.value}>{month.label}</option>)}</select></label><span className="period-context">Demo figures are illustrative; they are not filtered by month.</span></div></div>
              <div className="stats-grid">
                <Stat title="Total clients" value="24" note="Synthetic demo workspaces · Open clients" icon={<BriefcaseBusiness size={18}/>} tone="violet" onClick={() => go("Clients")}/>
                <Stat title="Invoices processed" value="1,284" note="Illustrative sample figure · Open reconciliation" icon={<FileSpreadsheet size={18}/>} tone="blue" onClick={() => go("Reconciliation")}/>
                <Stat title="Exact matches" value="1,096" note="Synthetic sample figure · Open reconciliation" icon={<Check size={18}/>} tone="green" onClick={() => go("Reconciliation")}/>
                <Stat title="Open exceptions" value="38" note="Synthetic sample figure · Review exceptions" icon={<Activity size={18}/>} tone="orange" onClick={() => go("Exceptions")}/>
              </div>
              <section className="panel full-panel"><div className="panel-heading"><div><h3>Demo data only</h3><p>Sign in and select an organization to see persisted workspace metrics.</p></div></div><p className="settings-preview-note">These figures are illustrative and are not connected to saved client or reconciliation records.</p></section>
            </>)}

          {section === "Clients" && (accessToken && organizationId
            ? <PersistentClientWorkspace session={{ accessToken, organizationId }} canManage={canManageClients}/>
            : accessToken
              ? <section className="panel full-panel placeholder-panel"><div className="placeholder-icon"><BriefcaseBusiness size={22}/></div><h3>Select an organization workspace</h3><p>Choose an active organization from the workspace selector in the top bar to load its saved client records.</p></section>
              : <section className="panel full-panel"><div className="panel-heading"><div><h3>All clients</h3><p>Illustrative sample records · Connect an account to load saved workspaces</p></div><button className="button button-primary" type="button" disabled title="Client creation will be enabled after authentication and secure workspace storage are implemented."><Plus size={16}/> Add client · Coming soon</button></div><div className="toolbar"><div className="search-box"><Search size={16}/><input aria-label="Search clients or GSTIN" value={clientSearch} onChange={e=>setClientSearch(e.target.value)} placeholder="Search clients or GSTIN"/></div><label className="filter-select-label"><Filter size={15}/><select className="filter-select" aria-label="Filter clients by status" value={clientStatusFilter} onChange={event=>setClientStatusFilter(event.target.value)}><option>All statuses</option><option>In review</option><option>Completed</option><option>Needs attention</option></select></label></div><div className="table-wrap"><table><thead><tr><th>CLIENT</th><th>GSTIN</th><th>PERIOD</th><th>RECORDS</th><th>MATCH RATE</th><th>STATUS</th></tr></thead><tbody>{clients.filter(c=>(c.name.toLowerCase().includes(clientSearch.toLowerCase())||c.gstin.toLowerCase().includes(clientSearch.toLowerCase()))&&(clientStatusFilter==="All statuses"||c.status===clientStatusFilter)).map(c=><tr key={c.name}><td><div className="client-cell"><div className={`client-avatar ${c.color}`}>{c.initials}</div><strong>{c.name}</strong></div></td><td className="muted-cell">{c.gstin}</td><td>{c.period}</td><td>{c.count}</td><td><strong>{c.matched}</strong></td><td><Status value={c.status}/></td></tr>)}{clients.filter(c=>(c.name.toLowerCase().includes(clientSearch.toLowerCase())||c.gstin.toLowerCase().includes(clientSearch.toLowerCase()))&&(clientStatusFilter==="All statuses"||c.status===clientStatusFilter)).length===0&&<tr><td colSpan={6} className="muted-cell">No sample clients match these filters.</td></tr>}</tbody></table></div></section>
          )}

          {section === "Exceptions" && (accessToken && organizationId ? <PersistentExceptionWorkspace session={{ accessToken, organizationId }} search={exceptionSearch} onSearch={setExceptionSearch}/> : <ExceptionWorkspace search={exceptionSearch} onSearch={setExceptionSearch} items={reviewItems} statuses={exceptionStatuses} notes={exceptionNotes} onStatusChange={(id,value)=>setExceptionStatuses(current=>({...current,[id]:value}))} onAddNote={(id,note)=>setExceptionNotes(current=>({...current,[id]:[...(current[id]||[]),note]}))}/>)} 

          <div className={section === "Reconciliation" ? "active-workspace" : "hidden-workspace"}><ReconciliationWorkspace onResult={handleLiveResult}/></div>

          {section === "Settings" && <div className="settings-layout">
            <section className="panel settings-intro">
              <div className="settings-profile-avatar">FH</div>
              <div className="settings-profile-copy"><span className="settings-kicker">PERSONAL WORKSPACE</span><h3>{accessToken ? "Authenticated account" : "Demo user"}</h3><p>{accessToken ? activeOrganization?.name || "Select an organization workspace" : "Practice admin · Demo account"}</p></div>
              <span className="settings-demo-tag">{accessToken ? "DEVELOPMENT" : "DEMO"}</span>
            </section>
            <div className="settings-grid">
              <section className="panel settings-card">
                <div className="settings-card-heading"><div className="settings-card-icon"><BriefcaseBusiness size={17}/></div><div><h3>Workspace details</h3><p>Current practice workspace</p></div></div>
                <div className="settings-detail"><span>Workspace name</span><strong>{activeOrganization?.name || "No organization selected"}</strong></div>
                <div className="settings-detail"><span>Access role</span><strong>{activeOrganization?.role || "Not authenticated"}</strong></div>
                <div className="settings-detail"><span>Environment</span><strong>{accessToken ? "Authenticated development POC" : "Demonstration only"}</strong></div>
              </section>
              <section className="panel settings-card">
                <div className="settings-card-heading"><div className="settings-card-icon"><LayoutGrid size={17}/></div><div><h3>Display preferences</h3><p>Adjust how the workspace looks</p></div></div>
                <PreferenceToggle label="Compact table density" description="Reduce row spacing in data tables." checked={compactDensity} onChange={setCompactDensity}/>
                <div className="settings-preview-note">Saved on this device only. It is not synced to an account or server.</div>
              </section>
              <section className="panel settings-card">
                <div className="settings-card-heading"><div className="settings-card-icon"><Bell size={17}/></div><div><h3>Notifications</h3><p>Choose which demo alerts are enabled</p></div></div>
                <PreferenceToggle label="Exception reminders" description="Show reminders for items awaiting review." checked={exceptionAlerts} onChange={setExceptionAlerts}/>
                <PreferenceToggle label="Daily practice summary" description="Preview a daily activity summary preference." checked={dailySummary} onChange={setDailySummary}/>
                <div className="settings-preview-note">Your choices are saved on this device only. Notification delivery is not connected in v0.1.</div>
              </section>
              <section className="panel settings-card">
                <div className="settings-card-heading"><div className="settings-card-icon"><ShieldCheck size={17}/></div><div><h3>Security &amp; access</h3><p>Production safeguards are not enabled yet</p></div></div>
                <div className="security-state"><span className="security-state-dot"/><div><strong>{accessToken ? "OIDC session active" : "Demo mode"}</strong><small>{accessToken ? "Protected API operations verify identity, organization membership and permissions." : "Connect an account to access protected organization workspaces."}</small></div></div>
                <div className="security-state"><span className="security-state-dot"/><div><strong>Development data boundary</strong><small>Use synthetic records only. Production identity operations, deployment controls and independent security review remain pending.</small></div></div>
              </section>
              <section className="panel settings-card" aria-labelledby="data-transparency-heading">
                <div className="settings-card-heading"><div className="settings-card-icon"><ShieldCheck size={17}/></div><div><h3 id="data-transparency-heading">Privacy, data use &amp; product limits</h3><p>Important information before using this development prototype</p></div></div>
                <div className="settings-detail"><span>Permitted data</span><strong>Synthetic / fictional records only</strong></div>
                <div className="settings-detail"><span>Storage</span><strong>{accessToken && organizationId ? "Development database may retain workspace records" : "Demo preview stays in browser memory"}</strong></div>
                <div className="settings-detail"><span>Tax and filing status</span><strong>Not tax advice · No GST filing</strong></div>
                <div className="settings-preview-note">Do not upload real GSTINs, invoices, taxpayer details, bank records, passwords or other personal/confidential information. Authenticated development workspaces can persist records in the connected development database; do not assume data is temporary or automatically deleted.</div>
                <div className="settings-preview-note">Reconciliation results are comparison aids for human review only. They do not determine input-tax-credit eligibility, certify compliance, submit returns or replace advice from a qualified tax professional.</div>
                <div className="settings-preview-note">A customer-facing privacy notice, terms of service, verified operator identity, support/grievance contact, retention schedule and deletion-request process have not been approved. No legal-compliance or security-certification claim is made.</div>
                <div className="settings-preview-note">If you encounter a security or privacy concern, stop using the prototype and report it through the project owner’s approved private channel. Do not send sensitive records or secrets in a public issue.</div>
              </section>
            </div>
            <div className="settings-footnote"><ShieldCheck size={15}/><span>Display and reminder preferences are stored locally on this device only. They are not synced to an account or server, and no notification delivery or production security service is connected.</span></div>
          </div>}
          {section === "Reports" && (accessToken && organizationId ? <PersistentReportsWorkspace session={{ accessToken, organizationId }}/> : <ReportsPanel result={liveResult}/>)}
          {section === "Team" && (accessToken && organizationId
            ? <PersistentTeamWorkspace session={{ accessToken, organizationId }} canView={activeOrganization?.role === "owner" || activeOrganization?.role === "admin"}/>
            : accessToken
              ? <section className="panel full-panel placeholder-panel"><div className="placeholder-icon"><Users size={22}/></div><h3>Select an organization workspace</h3><p>Choose an active organization in the top bar to load its team directory.</p></section>
              : <TeamPanel items={reviewItems} assignments={teamAssignments} onAssign={(id,member)=>setTeamAssignments(current=>({...current,[id]:member}))}/>)}
          <footer className="footer"><span>© 2026 Finance Helper</span><span>Built for clarity. Designed for control.</span><span><ShieldCheck size={13}/> {accessToken ? "Development environment" : "Demo environment"}</span></footer>
        </div>
      </main>
    </div>
  );
}


type ExceptionItem = { id: string; client: string; invoice: string; issue: string; amount: string; status: string; tone: string; detail?: string };

function ExceptionWorkspace({search,onSearch,items,statuses,notes,onStatusChange,onAddNote}:{search:string;onSearch:(value:string)=>void;items:ExceptionItem[];statuses:Record<string,string>;notes:Record<string,string[]>;onStatusChange:(id:string,value:string)=>void;onAddNote:(id:string,note:string)=>void}) {
  const [draft,setDraft] = useState("");
  const [selected,setSelected] = useState(items[0]?.id ?? "");
  const visible = items.filter(item=>(item.id+item.client+item.invoice+item.issue).toLowerCase().includes(search.toLowerCase()));
  const current = visible.find(item=>item.id===selected) || visible[0];
  const addNote = () => {
    if (!draft.trim() || !current) return;
    onAddNote(current.id,draft.trim());
    setDraft("");
  };
  return <div className="exception-workspace">
    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Exception queue</h3><p>Review differences from the latest CSV preview or sample queue — not a tax eligibility decision</p></div><span className="demo-tag-inline">DEMO DATA</span></div>
      <div className="toolbar"><div className="search-box"><Search size={16}/><input aria-label="Search exceptions" value={search} onChange={event=>onSearch(event.target.value)} placeholder="Search reference, client or invoice"/></div></div>
      <div className="exception-review-grid">
        <div className="exception-list">{visible.map(item=><button type="button" key={item.id} className={`exception-select-row ${selected===item.id || (!visible.some(row=>row.id===selected) && visible[0]?.id===item.id)?"selected":""}`} onClick={()=>setSelected(item.id)}><div><strong>{item.id}</strong><small>{item.client} · {item.invoice}</small><span>{item.issue}</span></div><Status value={statuses[item.id]||item.status}/></button>)}{visible.length===0&&<p className="empty-search">{items.length === 0 ? "No exceptions were detected in the latest preview." : "No sample exceptions match this search."}</p>}</div>
        {current&&<div className="exception-detail">
          <div className="detail-kicker">EXCEPTION DETAIL</div>
          <h3>{current.id}</h3><p>{current.client}</p>
          <div className="detail-fact"><span>Invoice reference</span><strong>{current.invoice}</strong></div>
          <div className="detail-fact"><span>Issue detected</span><strong>{current.issue}</strong></div>{current.detail && <div className="detail-fact"><span>Comparison detail</span><strong>{current.detail}</strong></div>}
          <div className="detail-fact"><span>Illustrative amount</span><strong>{current.amount}</strong></div>
          <label className="detail-label" htmlFor="exception-status">Review status</label>
          <select id="exception-status" value={statuses[current.id]||current.status} onChange={event=>onStatusChange(current.id,event.target.value)}><option>Open</option><option>Needs review</option><option>Assigned</option><option>Resolved</option></select>
          <div className="notes-heading">Review notes <span>{(notes[current.id]||[]).length}</span></div>
          {(notes[current.id]||[]).map((note,index)=><div className="review-note" key={index}>{note}<small>Added in this demo session</small></div>)}
          <textarea aria-label="Review note" value={draft} onChange={event=>setDraft(event.target.value)} placeholder="Add a review note…" rows={3}/>
          <button className="button button-primary add-note-button" type="button" onClick={addNote} disabled={!draft.trim()}>Add note</button>
          <p className="settings-preview-note">Status changes and notes remain available while navigating this app, but reset on refresh. They are not saved to a server or recorded in a durable audit log.</p>
        </div>}
      </div>
    </section>
  </div>;
}

function downloadLatestRunReport(result: ReconciliationResult) {
  const rows = [
    ["Finance Helper reconciliation preview workpaper"],
    ["Rules version", result.rules_version],
    ["Generated at", new Date().toISOString()],
    ["GSTR-2B records", result.gstr2b_count],
    ["Purchase register records", result.purchase_count],
    ["Total classifications", result.result_count],
    [],
    ["Category", "Count"],
    ...Object.entries(result.category_counts),
    [],
    ["Classification", "Supplier GSTIN", "Document type", "Invoice number", "GSTR-2B rows", "Purchase rows", "Differences", "Explanation"],
    ...result.results.map(item => [item.category,item.match_key.supplier_gstin,item.match_key.document_type,item.match_key.invoice_number,item.gstr2b_rows.join("; "),item.purchase_rows.join("; "),item.differences.map(diff=>diff.field + ": " + diff.gstr2b_value + " / " + diff.purchase_value).join(" | "),item.explanation])
  ];
  const csv = rows.map(row=>row.map(value=>{
    const raw=String(value ?? "");
    const safe=/^\s*[=+@-]/.test(raw) ? "'" + raw : raw;
    return '"' + safe.replace(/"/g,'""') + '"';
  }).join(",")).join("\r\n");
  downloadCsvFile(["\uFEFF", csv], "finance-helper-latest-reconciliation-workpaper.csv");
}

function ReportsPanel({result}:{result:ReconciliationResult|null}) {
  if (!result) return <div className="workflow-page"><section className="panel full-panel"><div className="panel-heading"><div><h3>Practice reports</h3><p>Run a reconciliation to generate a report from actual preview results</p></div><span className="demo-tag-inline">NO RUN YET</span></div><div className="empty-search">No reconciliation report is available yet. Open Reconciliation, upload the two synthetic CSV files and run the preview.</div></section><section className="panel full-panel audit-panel"><div className="panel-heading"><div><h3><ClipboardList size={17}/> Activity & audit</h3><p>Persistent audit logging is not implemented in this prototype.</p></div><span className="demo-tag-inline">NOT CONNECTED</span></div></section></div>;
  const exact=result.category_counts.exact_match||0;
  const exceptions=result.result_count-exact;
  const matchRate=result.result_count ? (exact/result.result_count*100).toFixed(1) : "0.0";
  return <div className="workflow-page">
    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Latest reconciliation report</h3><p>Rules {result.rules_version} · generated from the latest in-memory preview</p></div><button className="button button-primary" onClick={()=>downloadLatestRunReport(result)}><Download size={16}/> Export workpaper</button></div>
      <div className="report-metrics">
        <div className="report-metric"><span>Classifications</span><strong>{result.result_count.toLocaleString("en-IN")}</strong><small>Across both uploaded files</small></div>
        <div className="report-metric"><span>Exact matches</span><strong>{exact.toLocaleString("en-IN")}</strong><small>{matchRate}% of classifications</small></div>
        <div className="report-metric"><span>Review required</span><strong>{exceptions.toLocaleString("en-IN")}</strong><small>Not an ITC eligibility decision</small></div>
      </div>
      <div className="table-wrap"><table><thead><tr><th>CLASSIFICATION</th><th>COUNT</th></tr></thead><tbody>{Object.entries(result.category_counts).map(([category,count])=><tr key={category}><td>{category.replaceAll("_"," ")}</td><td>{count.toLocaleString("en-IN")}</td></tr>)}</tbody></table></div>
      <p className="settings-preview-note">{result.disclaimer} The report is held in browser memory only and disappears when the page is refreshed.</p>
    </section>
  </div>;
}

function TeamPanel({items,assignments,onAssign}:{items:ExceptionItem[];assignments:Record<string,string>;onAssign:(id:string,member:string)=>void}) {
  const members = [
    {name:"S. Alam",role:"Practice admin",initials:"SA",tone:"lavender"},
    {name:"Priya Sharma",role:"Reviewer",initials:"PS",tone:"mint"},
    {name:"Rahul Das",role:"Preparer",initials:"RD",tone:"peach"}
  ];
  return <div className="workflow-page">
    <section className="panel full-panel">
      <div className="panel-heading"><div><h3>Practice team</h3><p>Sample members and roles for this demo workspace</p></div><span className="demo-tag-inline">DEMO ONLY</span></div>
      <div className="team-grid">{members.map(member=><div className="team-member" key={member.name}><div className={`team-avatar ${member.tone}`}>{member.initials}</div><div><strong>{member.name}</strong><span>{member.role}</span></div><span className="member-status">Sample</span></div>)}</div>
    </section>
    <section className="panel full-panel">
      <div className="panel-heading"><div><h3><UserPlus size={17}/> Exception assignments</h3><p>Change the sample owner for each open case</p></div></div>
      <div className="assignment-list">{items.map(item=><div className="assignment-row" key={item.id}><div><strong>{item.id}</strong><span>{item.client} · {item.issue}</span></div><select aria-label={`Assign ${item.id}`} value={assignments[item.id] || "Unassigned"} onChange={event=>onAssign(item.id,event.target.value)}><option>Unassigned</option><option>Priya Sharma</option><option>Rahul Das</option><option>S. Alam</option></select></div>)}</div>
      <p className="settings-preview-note">Assignments remain available while navigating this app, but reset on refresh. Login, permissions, shared storage and durable audit history are not implemented.</p>
    </section>
  </div>;
}

function PreferenceToggle({label,description,checked,onChange}:{label:string;description:string;checked:boolean;onChange:(value:boolean)=>void}) {
  return <div className="preference-toggle-row"><div><strong>{label}</strong><span>{description}</span></div><button type="button" role="switch" aria-checked={checked} aria-label={label} className={`preference-switch ${checked ? "is-on" : ""}`} onClick={()=>onChange(!checked)}><i/></button></div>;
}

function Stat({title,value,note,icon,tone,trend,onClick}:{title:string;value:string;note:string;icon:ReactNode;tone:string;trend?:"up"|"down";onClick?:()=>void}) {
  const content = <><div className="stat-top"><span>{title}</span><div className={`stat-icon ${tone}`}>{icon}</div></div><div className="stat-value">{value}</div><div className="stat-note">{trend && (trend==="up"?<ArrowUpRight size={14}/>:<ArrowDownRight size={14}/>)}{note}</div></>;
  return onClick
    ? <button className="stat-card stat-card-action" type="button" onClick={onClick} aria-label={`${title}: ${value}. ${note}`}>{content}</button>
    : <div className="stat-card">{content}</div>;
}
function Status({value}:{value:string}) {
  const tone=value==="Completed"||value==="Resolved"?"green":value==="Open"||value==="Needs attention"?"red":value==="Assigned"?"blue":"amber";
  return <span className={`status ${tone}`}><i/>{value}</span>;
}

export default App;