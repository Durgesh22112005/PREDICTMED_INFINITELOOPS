import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar.jsx';
import { Topbar } from './Topbar.jsx';
import './layout.css';
export function AppLayout() { return <div className="app-shell"><Sidebar /><div className="app-main"><Topbar /><main className="page-content"><Outlet /></main><footer className="app-footer">PredictMed • Clinical decision support workspace</footer></div></div>; }
