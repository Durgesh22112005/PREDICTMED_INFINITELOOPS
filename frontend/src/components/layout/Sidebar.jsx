import { Activity, BarChart3, FlaskConical, LayoutDashboard, LogOut, ShieldCheck, Users, UserRound, UploadCloud, X } from 'lucide-react';
import { NavLink } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext.jsx';
import { roleLabel } from '../../utils/format.js';
import { useState } from 'react';

const NAV_GROUPS = [
  { title: 'OVERVIEW', links: [{ to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, roles: null }] },
  { title: 'PATIENT CARE', links: [
    { to: '/patients', label: 'Patient records', icon: Users, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
    { to: '/laboratory', label: 'Lab history', icon: FlaskConical, roles: ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'] },
  ] },
  { title: 'LAB OPERATIONS', links: [
    { to: '/laboratory/upload', label: 'CSV ingestion', icon: UploadCloud, roles: ['ADMIN', 'CLINICAL_REVIEWER'] },
    { to: '/laboratory/batches', label: 'Batch history', icon: Activity, roles: ['ADMIN', 'CLINICAL_REVIEWER'] },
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
