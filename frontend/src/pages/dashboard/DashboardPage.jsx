import { Activity, ArrowRight, ClipboardList, FileSpreadsheet, FlaskConical, ShieldCheck, UploadCloud, UserPlus, UserRound, Users } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useEffect, useState } from 'react';
import { useAuth } from '../../context/AuthContext.jsx';
import { patientService } from '../../services/patientService.js';
import { labService } from '../../services/labService.js';
import { monitoringService } from '../../services/monitoringService.js';
import { userService } from '../../services/userService.js';
import { getApiError } from '../../services/apiClient.js';
import { formatDate, roleLabel } from '../../utils/format.js';
import { PageHeader } from '../../components/common/PageHeader.jsx';
import { EmptyState, ErrorState, Spinner } from '../../components/common/States.jsx';

const PATIENT_ROLES = ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'];
const INGEST_ROLES = ['ADMIN', 'CLINICAL_REVIEWER'];

const ACTIONS = {
  ADMIN: [
    { to: '/users', label: 'Create team account', detail: 'Set roles and account access', icon: UserPlus },
    { to: '/patients/new', label: 'Register patient', detail: 'Add a patient record', icon: Users },
    { to: '/laboratory/upload', label: 'Import laboratory CSV', detail: 'Review accepted and failed rows', icon: UploadCloud },
    { to: '/trustguard', label: 'Review data quality', detail: 'Open TrustGuard validation results', icon: ShieldCheck },
    { to: '/ml/datasets', label: 'Manage datasets', detail: 'Inspect imports and label readiness', icon: FileSpreadsheet },
  ],
  CLINICAL_REVIEWER: [
    { to: '/patients/new', label: 'Register patient', detail: 'Add a patient record', icon: UserPlus },
    { to: '/patients', label: 'Review patients', detail: 'Open your assigned patient list', icon: ClipboardList },
    { to: '/laboratory/upload', label: 'Import laboratory CSV', detail: 'Review row-level ingestion results', icon: UploadCloud },
    { to: '/trustguard', label: 'Run TrustGuard', detail: 'Validate assigned patient observations', icon: ShieldCheck },
  ],
  CARE_MANAGER: [
    { to: '/patients/new', label: 'Register patient', detail: 'You’ll be assigned access automatically', icon: UserPlus },
    { to: '/patients', label: 'Open patient list', detail: 'Review patients assigned to you', icon: ClipboardList },
    { to: '/profile', label: 'Review your profile', detail: 'Update your account information', icon: UserRound },
  ],
  DATA_ANALYST: [
    { to: '/profile', label: 'Review your profile', detail: 'Check your account and role', icon: UserRound },
    { to: '/trustguard', label: 'Review data quality', detail: 'See accessible TrustGuard results', icon: ShieldCheck },
    { to: '/ml/datasets', label: 'Manage datasets', detail: 'Inspect dataset readiness and imports', icon: FileSpreadsheet },
  ],
};

export function DashboardPage() {
  const { user } = useAuth();
  const [patients, setPatients] = useState(null);
  const [batches, setBatches] = useState(null);
  const [auditEvents, setAuditEvents] = useState(null);
  const [accounts, setAccounts] = useState(null);
  const [errors, setErrors] = useState({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    const requests = [];
    if (PATIENT_ROLES.includes(user.role)) requests.push(['patients', patientService.list({ page: 1, page_size: 6, sort_by: 'created_at', sort_order: 'desc' })]);
    if (user.role === 'ADMIN') {
      requests.push(['audit', monitoringService.auditLogs({ offset: 0, limit: 6 })]);
      requests.push(['accounts', userService.list(0, 5)]);
    } else if (INGEST_ROLES.includes(user.role)) requests.push(['batches', labService.batches({ page: 1, page_size: 5 })]);

    Promise.all(requests.map(async ([key, promise]) => {
      try { return [key, await promise, null]; }
      catch (error) { return [key, null, getApiError(error)]; }
    })).then((results) => {
      if (!alive) return;
      const nextErrors = {};
      results.forEach(([key, value, error]) => {
        if (error) { nextErrors[key] = error; return; }
        if (key === 'patients') setPatients(value);
        if (key === 'batches') setBatches(value.items);
        if (key === 'audit') setAuditEvents(value);
        if (key === 'accounts') setAccounts(value);
      });
      setErrors(nextErrors);
      setLoading(false);
    });
    return () => { alive = false; };
  }, [user.role]);

  const analyst = user.role === 'DATA_ANALYST';
  const noPatients = patients?.total === 0;

  return <>
    <PageHeader eyebrow={`${roleLabel(user.role).toUpperCase()} WORKSPACE`} title={`Welcome, ${user.full_name?.split(' ')[0] || 'there'}`} description={workspaceSummary(user.role)} />

    <section className="welcome-panel"><div className="welcome-copy"><span className="welcome-tag"><ShieldCheck size={14} /> PHASE 1 WORKSPACE</span><h2>{analyst ? 'Your account is ready.' : welcomeTitle(user.role, noPatients)}</h2><p>{analyst ? 'Patient-identifiable and laboratory records are not available to the Data Analyst role in this phase. Analytics workflows are planned for a later phase.' : welcomeDescription(user.role, noPatients)}</p><div className="welcome-actions">{!analyst && <Link className="button light" to={noPatients && user.role !== 'ADMIN' ? '/patients/new' : '/patients'}>{noPatients && user.role !== 'ADMIN' ? 'Register a patient' : 'Open patient workspace'} <ArrowRight size={16} /></Link>}<Link className="welcome-secondary" to="/profile">My profile <ArrowRight size={15} /></Link></div></div><div className="welcome-art"><div className="art-orbit orbit-one"/><div className="art-orbit orbit-two"/><div className="art-center"><ActivityIcon /></div><span className="art-node node-one"><Users size={18} /></span><span className="art-node node-two"><FlaskConical size={17} /></span><span className="art-node node-three"><FileSpreadsheet size={17} /></span></div></section>

    <section className="next-steps-section"><div className="section-heading"><div><div className="eyebrow">YOUR NEXT STEPS</div><h2>{analyst ? 'Account and access' : 'Work to do'}</h2></div><span className="subtle-label">Actions available to your role</span></div><div className="quick-actions-grid">{ACTIONS[user.role].map(({ to, label, detail, icon: Icon }) => <Link className="quick-action-card" to={to} key={to}><span className="quick-action-icon"><Icon size={18} /></span><span className="quick-action-copy"><strong>{label}</strong><small>{detail}</small></span><ArrowRight size={15} className="quick-action-arrow" /></Link>)}</div></section>

    {!analyst && <div className="dashboard-metrics"><Metric icon={Users} label="Patients you can access" value={loading ? null : errors.patients ? 'Unavailable' : patients?.total ?? '—'} hint="Patient-level access is checked by the backend." link="/patients" linkText="Open patient list" /><Metric icon={FlaskConical} label="Laboratory permissions" value={user.role === 'CARE_MANAGER' ? 'Read only' : 'Read and add'} hint={user.role === 'CARE_MANAGER' ? 'CSV import and lab entry are restricted for Care Managers.' : 'Access is role and patient-assignment scoped.'} link="/laboratory" linkText="Review laboratory" />{user.role === 'ADMIN' ? <Metric icon={ShieldCheck} label="Administrator tools" value="Available" hint="Manage accounts, patient assignments, and audit activity." link="/users" linkText="Manage accounts" /> : <Metric icon={UserRound} label="Current role" value={roleLabel(user.role)} hint="Permissions come from the authenticated backend profile." link="/profile" linkText="View profile" />}</div>}

    {analyst ? <section className="panel analyst-phase-note"><div className="card-icon violet"><Activity size={19} /></div><div><div className="eyebrow">ANALYTICS WORKSPACE</div><h2>Analytics is not enabled in Phase 1</h2><p>This phase does not provide the Data Analyst with a patient-identifiable view or analytics screens. Your role is recognized and patient routes remain restricted.</p></div></section> : <div className="dashboard-data-grid">
      <section className="panel dashboard-data-panel"><div className="panel-heading"><div><div className="eyebrow">PATIENT WORKSPACE</div><h2>Recently added patients</h2></div><Link to="/patients" className="text-link">View all <ArrowRight size={15} /></Link></div>
        {loading && <Spinner label="Loading your authorized patient list…" />}
        {!loading && errors.patients && <ErrorState message={errors.patients} />}
        {!loading && !errors.patients && patients?.items.length === 0 && <EmptyState title="No patients are assigned to this account" text={user.role === 'ADMIN' ? 'Register a patient to start the workspace.' : 'Register a patient to create an assigned record, or ask an administrator to grant access to existing patients.'} action={<Link className="button primary small" to="/patients/new">Register patient</Link>} />}
        {!loading && !errors.patients && patients?.items.length > 0 && <div className="table-scroll"><table className="dashboard-patient-table"><thead><tr><th>Patient reference</th><th>Age</th><th>CKD stage</th><th>Record added</th><th /></tr></thead><tbody>{patients.items.map((patient) => <tr key={patient.id}><td><Link to={`/patients/${patient.id}`} className="patient-ref"><span className="patient-initial">{patient.patient_reference.slice(0,1)}</span><strong>{patient.patient_reference}</strong></Link></td><td>{patient.age}</td><td>{patient.ckd_stage || <span className="muted-cell">Not recorded</span>}</td><td>{formatDate(patient.created_at)}</td><td><Link to={`/patients/${patient.id}`} className="row-link">Open <ArrowRight size={13} /></Link></td></tr>)}</tbody></table></div>}
      </section>

      {user.role === 'ADMIN' ? <section className="panel dashboard-data-panel"><div className="panel-heading"><div><div className="eyebrow">ADMINISTRATION</div><h2>Recent team accounts</h2></div><Link to="/users" className="text-link">Manage users <ArrowRight size={15} /></Link></div>{loading ? <Spinner label="Loading accounts…" /> : errors.accounts ? <ErrorState message={errors.accounts} /> : accounts?.length === 0 ? <EmptyState title="No team accounts returned" text="Create an account for each team member and assign the appropriate role." action={<Link to="/users" className="button primary small">Create account</Link>} /> : <div className="compact-account-list">{accounts?.map((account) => <div className="compact-account-row" key={account.id}><span className="patient-initial"><UserRound size={14} /></span><div><strong>{account.full_name}</strong><small>{account.email}</small></div><span className="role-badge">{roleLabel(account.role)}</span></div>)}</div>}</section> : <section className="panel dashboard-data-panel"><div className="panel-heading"><div><div className="eyebrow">LABORATORY WORKSPACE</div><h2>{user.role === 'CLINICAL_REVIEWER' ? 'Recent CSV ingestions' : 'Laboratory access'}</h2></div>{user.role === 'CLINICAL_REVIEWER' && <Link to="/laboratory/batches" className="text-link">Batch history <ArrowRight size={15} /></Link>}</div>{user.role === 'CLINICAL_REVIEWER' ? <BatchPreview loading={loading} error={errors.batches} batches={batches} /> : <div className="care-lab-note"><FlaskConical size={18} /><div><strong>View assigned patient lab history</strong><p>Choose a patient from your authorized list to review their recorded laboratory observations.</p><Link to="/laboratory" className="text-link">Open laboratory records <ArrowRight size={14} /></Link></div></div>}</section>}
    </div>}

    {user.role === 'ADMIN' && <section className="panel dashboard-activity"><div className="panel-heading"><div><div className="eyebrow">AUDIT AND MONITORING</div><h2>Recent application activity</h2></div><span className="subtle-label">Administrator-only records</span></div>{loading ? <Spinner label="Loading audit activity…" /> : errors.audit ? <ErrorState message={errors.audit} /> : auditEvents?.length === 0 ? <EmptyState title="No audit events returned" text="Supported application events will appear here as users work in PredictMed." /> : <div className="activity-list">{auditEvents?.map((event) => <div className="activity-row" key={event.id}><span className="activity-mark"><ShieldCheck size={17} /></span><span className="activity-main"><strong>{event.action.replaceAll('.', ' · ')}</strong><small>{formatDate(event.created_at)} · {event.entity_type}</small></span><span className="activity-count">{event.correlation_id ? `Request ${event.correlation_id.slice(0,8)}` : 'Audit event'}</span></div>)}</div>}</section>}
  </>;
}

function Metric({ icon: Icon, label, value, hint, link, linkText }) {
  return <article className="overview-card"><div className="card-icon blue"><Icon size={18} /></div><div className="overview-label">{label}</div><div className={`overview-value ${typeof value === 'string' && value.length > 14 ? 'compact' : ''}`}>{value === null ? '—' : value}</div><div className="overview-foot">{hint}</div>{link && <Link to={link} className="card-link">{linkText} <ArrowRight size={14} /></Link>}</article>;
}

function BatchPreview({ loading, error, batches }) {
  if (loading) return <Spinner label="Loading ingestion history…" />;
  if (error) return <ErrorState message={error} />;
  if (!batches?.length) return <EmptyState title="No CSV uploads yet" text="Upload a file to create a batch. Accepted and failed rows will be reported by the backend." action={<Link className="button primary small" to="/laboratory/upload">Upload CSV</Link>} />;
  return <div className="activity-list">{batches.slice(0,4).map((batch) => <Link className="activity-row" key={batch.id} to={`/laboratory/batches/${batch.id}`}><span className="activity-mark"><FileSpreadsheet size={16} /></span><span className="activity-main"><strong>{batch.file_name}</strong><small>{formatDate(batch.created_at)}</small></span><span className={`status-pill ${batch.status.toLowerCase()}`}>{batch.status.replaceAll('_',' ')}</span><span className="activity-count">{batch.accepted_records} accepted · {batch.failed_records} failed</span><ArrowRight size={14} className="activity-arrow" /></Link>)}</div>;
}

function workspaceSummary(role) {
  if (role === 'ADMIN') return 'Set up users, control patient access, and monitor supported application activity.';
  if (role === 'CLINICAL_REVIEWER') return 'Review assigned patient records, diagnoses, laboratory observations, and CSV imports.';
  if (role === 'CARE_MANAGER') return 'Manage your assigned patient records and review their laboratory history.';
  return 'Your account is restricted from patient-identifiable workflows in Phase 1.';
}
function welcomeTitle(role, noPatients) {
  if (role === 'ADMIN') return 'Set up your care workspace.';
  if (noPatients) return 'Start with an authorized patient record.';
  return role === 'CLINICAL_REVIEWER' ? 'Review patient records and incoming lab data.' : 'Keep your assigned patient records organized.';
}
function welcomeDescription(role, noPatients) {
  if (role === 'ADMIN') return 'Create team accounts, register patient records, assign access, and review backend audit activity.';
  if (noPatients) return 'This account has no assigned patient records yet. You can register a patient, or ask an administrator to assign existing records.';
  return role === 'CLINICAL_REVIEWER' ? 'Open an assigned patient history or process a laboratory CSV and review every accepted or failed row.' : 'Open an assigned patient to review history and laboratory data. Records you register are assigned to your account.';
}
function ActivityIcon() { return <div className="activity-icon"><FlaskConical size={34} /></div>; }
