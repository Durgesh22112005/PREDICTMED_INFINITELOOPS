import { AlertCircle, LoaderCircle, SearchX } from 'lucide-react';
export function LoadingScreen({ label = 'Loading…' }) { return <div className="loading-screen"><LoaderCircle className="spin" size={22} /><span>{label}</span></div>; }
export function Spinner({ label = 'Loading data…' }) { return <div className="inline-state"><LoaderCircle className="spin" size={18} />{label}</div>; }
export function ErrorState({ message, onRetry }) { return <div className="state-card error-state"><AlertCircle size={22} /><div><strong>We couldn’t load this information</strong><p>{message}</p>{onRetry && <button className="button secondary small" onClick={onRetry}>Try again</button>}</div></div>; }
export function EmptyState({ title = 'No records yet', text = 'Items will appear here when data is available.', action }) { return <div className="empty-state"><span className="empty-icon"><SearchX size={21} /></span><strong>{title}</strong><p>{text}</p>{action}</div>; }
