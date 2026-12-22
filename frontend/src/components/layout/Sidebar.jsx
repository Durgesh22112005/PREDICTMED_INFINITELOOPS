import { Activity, BarChart3, Database, FlaskConical, LayoutDashboard, LogOut, ShieldCheck, Users, UserRound, UploadCloud, X } from 'lucide-react';
import { NavLink } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext.jsx';
import { roleLabel } from '../../utils/format.js';
import { useState } from 'react';

const NAV_GROUPS = [
  { title: 'OVERVIEW', links: [{ to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, roles: null }] },
  { title: 'PATIENT CARE', links: [
    { to: '/patients', label: 'Patient records', icon: Users, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
    { to: '/care-workflow', label: 'Review and follow-up', icon: Activity, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
    { to: '/laboratory', label: 'Lab history', icon: FlaskConical, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
  ] },
  { title: 'LAB OPERATIONS', links: [
    { to: '/laboratory/upload', label: 'CSV ingestion', icon: UploadCloud, roles: ['ADMIN', 'CLINICAL_REVIEWER'] },
    { to: '/laboratory/batches', label: 'Batch history', icon: Activity, roles: ['ADMIN', 'CLINICAL_REVIEWER'] },
  ] },
  { title: 'TRUSTGUARD', links: [
    { to: '/trustguard', label: 'Validation dashboard', icon: ShieldCheck, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'] },
    { to: '/trustguard/runs', label: 'Validation runs', icon: Activity, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'] },
    { to: '/trustguard/issues', label: 'Data quality issues', icon: FlaskConical, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'] },
    { to: '/trustguard/quarantine', label: 'Quarantine', icon: ShieldCheck, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'] },
    { to: '/trustguard/reports', label: 'Quality reports', icon: BarChart3, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'] },
  ] },
  { title: 'CKD INTELLIGENCE', links: [
    { to: '/patients', label: 'Patient timelines', icon: Activity, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
  ] },
  { title: 'AGENTIC INTELLIGENCE', links: [
    { to: '/agents', label: 'Agent dashboard', icon: Activity, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
    { to: '/agents/run', label: 'Run an agent', icon: ShieldCheck, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
    { to: '/orchestrations', label: 'Orchestration', icon: Activity, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
    { to: '/orchestrations/history', label: 'Orchestration history', icon: BarChart3, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
  ] },
  { title: 'ML INTELLIGENCE', links: [
    { to: '/ml/approval', label: 'Model approval', icon: ShieldCheck, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'] },
    { to: '/ml/datasets', label: 'Datasets', icon: Database, roles: ['ADMIN', 'DATA_ANALYST'] },
    { to: '/ml/training', label: 'Model training', icon: BarChart3, roles: ['ADMIN', 'DATA_ANALYST'] },
    { to: '/ml/models', label: 'Model registry', icon: ShieldCheck, roles: ['ADMIN', 'DATA_ANALYST'] },
    { to: '/ml/evaluations', label: 'Evaluations', icon: Activity, roles: ['ADMIN', 'DATA_ANALYST'] },
  ] },
  { title: 'MONITORING', links: [
    { to: '/monitoring/data', label: 'Data monitoring', icon: Activity, roles: ['ADMIN', 'DATA_ANALYST', 'CLINICAL_REVIEWER'] },
    { to: '/monitoring/models', label: 'Model monitoring', icon: BarChart3, roles: ['ADMIN', 'DATA_ANALYST'] },
    { to: '/monitoring/audit', label: 'Audit history', icon: ShieldCheck, roles: ['ADMIN'] },
  ] },
  { title: 'ADMINISTRATION', links: [{ to: '/users', label: 'Team accounts', icon: ShieldCheck, roles: ['ADMIN'] }] },
  { title: 'ACCOUNT', links: [{ to: '/profile', label: 'My profile', icon: UserRound, roles: null }] },
];

export function Sidebar() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const visibleGroups = NAV_GROUPS.map((group) => ({ ...group, links: group.links.filter((link) => !link.roles || link.roles.includes(user.role)) })).filter((group) => group.links.length);
  const roleNote = user.role === 'DATA_ANALYST' ? 'Patient routes are restricted' : 'Access is enforced by the API';

  return <><button className="mobile-menu-button" aria-label="Open navigation" onClick={() => setOpen(true)}><BarChart3 size={19} /></button>{open && <button className="sidebar-scrim" aria-label="Close navigation" onClick={() => setOpen(false)} />}
    <aside className={`sidebar ${open ? 'sidebar-open' : ''}`}><div className="brand"><div className="brand-mark"><Activity size={21} /></div><div><strong>Predict<span>Med</span></strong><small>CKD INTELLIGENCE</small></div><button className="sidebar-close" aria-label="Close navigation" onClick={() => setOpen(false)}><X size={18} /></button></div>
      <nav className="grouped-navigation">{visibleGroups.map((group) => <div className="nav-group" key={group.title}><div className="workspace-label">{group.title}</div>{group.links.map(({ to, label, icon: Icon }) => <NavLink key={to} to={to} onClick={() => setOpen(false)} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}><Icon size={18} strokeWidth={1.8} /><span>{label}</span></NavLink>)}</div>)}</nav>
      <div className="sidebar-spacer" /><div className="sidebar-note"><span className="online-dot" /><div><strong>{roleLabel(user.role)} workspace</strong><small>{roleNote}</small></div></div><button className="sidebar-logout" onClick={() => void logout()}><LogOut size={17} /> Sign out</button>
      <div className="sidebar-user"><div className="avatar">{user.full_name?.slice(0, 1).toUpperCase()}</div><div className="sidebar-user-copy"><strong>{user.full_name}</strong><small>{roleLabel(user.role)}</small></div></div>
    </aside></>;
}
