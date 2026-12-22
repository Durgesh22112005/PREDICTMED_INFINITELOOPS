import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '../components/common/ProtectedRoute.jsx';
import { AppLayout } from '../components/layout/AppLayout.jsx';
import { LoginPage } from '../pages/auth/LoginPage.jsx';
import { RegisterPage } from '../pages/auth/RegisterPage.jsx';
import { DashboardPage } from '../pages/dashboard/DashboardPage.jsx';
import { PatientsPage } from '../pages/patients/PatientsPage.jsx';
import { PatientFormPage } from '../pages/patients/PatientFormPage.jsx';
import { LaboratoryPage } from '../pages/laboratory/LaboratoryPage.jsx';
import { CsvUploadPage } from '../pages/laboratory/CsvUploadPage.jsx';
import { BatchesPage, BatchDetailPage } from '../pages/laboratory/BatchesPage.jsx';
import { ProfilePage } from '../pages/ProfilePage.jsx';
import { UsersPage } from '../pages/UsersPage.jsx';
import { UnauthorizedPage, NotFoundPage } from '../pages/StatusPages.jsx';
import { CareWorkflowPage } from '../pages/CareWorkflowPage.jsx';
import { MonitoringPage } from '../pages/MonitoringPage.jsx';
import { ModelApprovalPage } from '../pages/ModelApprovalPage.jsx';
import { Spinner } from '../components/common/States.jsx';

const PatientDetailPage = lazy(() => import('../pages/patients/PatientDetailPage.jsx').then((module) => ({ default: module.PatientDetailPage })));
const TrustGuardPage = lazy(() => import('../pages/intelligence/TrustGuardPage.jsx').then((module) => ({ default: module.TrustGuardPage })));
const MlWorkspacePage = lazy(() => import('../pages/intelligence/MlWorkspacePage.jsx').then((module) => ({ default: module.MlWorkspacePage })));
const AgentDashboard = lazy(() => import('../pages/agents/AgentWorkspaces.jsx').then((module) => ({ default: module.AgentDashboard })));
const AgentRunPage = lazy(() => import('../pages/agents/AgentWorkspaces.jsx').then((module) => ({ default: module.AgentRunPage })));
const AgentExecutionPage = lazy(() => import('../pages/agents/AgentWorkspaces.jsx').then((module) => ({ default: module.AgentExecutionPage })));
const OrchestrationPage = lazy(() => import('../pages/agents/AgentWorkspaces.jsx').then((module) => ({ default: module.OrchestrationPage })));
const OrchestrationHistoryPage = lazy(() => import('../pages/agents/AgentWorkspaces.jsx').then((module) => ({ default: module.OrchestrationHistoryPage })));
const OrchestrationDetailPage = lazy(() => import('../pages/agents/AgentWorkspaces.jsx').then((module) => ({ default: module.OrchestrationDetailPage })));
const lazyPage = (Page) => <Suspense fallback={<Spinner label="Loading workspace…" />}><Page /></Suspense>;

const PATIENT_ROLES = ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'];
const LAB_READ = ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'];
const LAB_WRITE = ['ADMIN', 'CLINICAL_REVIEWER'];
const TRUSTGUARD_ROLES = ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'];
const ML_ROLES = ['ADMIN', 'DATA_ANALYST'];

export default function App() {
  return <Routes>
    <Route path="/login" element={<LoginPage />} />
    <Route path="/register" element={<RegisterPage />} />
    <Route path="/unauthorized" element={<UnauthorizedPage />} />
    <Route element={<ProtectedRoute />}><Route element={<AppLayout />}>
      <Route index element={<Navigate to="/dashboard" replace />} />
      <Route path="dashboard" element={<DashboardPage />} />
      <Route path="patients" element={<ProtectedRoute roles={PATIENT_ROLES}><PatientsPage /></ProtectedRoute>} />
      <Route path="patients/new" element={<ProtectedRoute roles={PATIENT_ROLES}><PatientFormPage /></ProtectedRoute>} />
      <Route path="patients/:id" element={<ProtectedRoute roles={PATIENT_ROLES}>{lazyPage(PatientDetailPage)}</ProtectedRoute>} />
      <Route path="laboratory" element={<ProtectedRoute roles={LAB_READ}><LaboratoryPage /></ProtectedRoute>} />
      <Route path="laboratory/upload" element={<ProtectedRoute roles={LAB_WRITE}><CsvUploadPage /></ProtectedRoute>} />
      <Route path="laboratory/batches" element={<ProtectedRoute roles={LAB_WRITE}><BatchesPage /></ProtectedRoute>} />
      <Route path="laboratory/batches/:id" element={<ProtectedRoute roles={LAB_WRITE}><BatchDetailPage /></ProtectedRoute>} />
      <Route path="users" element={<ProtectedRoute roles={['ADMIN']}><UsersPage /></ProtectedRoute>} />
      <Route path="trustguard" element={<ProtectedRoute roles={TRUSTGUARD_ROLES}>{lazyPage(TrustGuardPage)}</ProtectedRoute>} />
      <Route path="trustguard/runs" element={<ProtectedRoute roles={TRUSTGUARD_ROLES}>{lazyPage(TrustGuardPage)}</ProtectedRoute>} />
      <Route path="trustguard/issues" element={<ProtectedRoute roles={TRUSTGUARD_ROLES}>{lazyPage(TrustGuardPage)}</ProtectedRoute>} />
      <Route path="trustguard/quarantine" element={<ProtectedRoute roles={TRUSTGUARD_ROLES}>{lazyPage(TrustGuardPage)}</ProtectedRoute>} />
      <Route path="trustguard/reports" element={<ProtectedRoute roles={TRUSTGUARD_ROLES}>{lazyPage(TrustGuardPage)}</ProtectedRoute>} />
      <Route path="ml/datasets" element={<ProtectedRoute roles={ML_ROLES}>{lazyPage(MlWorkspacePage)}</ProtectedRoute>} />
      <Route path="ml/training" element={<ProtectedRoute roles={ML_ROLES}>{lazyPage(MlWorkspacePage)}</ProtectedRoute>} />
      <Route path="ml/models" element={<ProtectedRoute roles={ML_ROLES}>{lazyPage(MlWorkspacePage)}</ProtectedRoute>} />
      <Route path="ml/evaluations" element={<ProtectedRoute roles={ML_ROLES}>{lazyPage(MlWorkspacePage)}</ProtectedRoute>} />
      <Route path="agents" element={<ProtectedRoute roles={PATIENT_ROLES}>{lazyPage(AgentDashboard)}</ProtectedRoute>} />
      <Route path="agents/run" element={<ProtectedRoute roles={PATIENT_ROLES}>{lazyPage(AgentRunPage)}</ProtectedRoute>} />
      <Route path="agent-executions/:id" element={<ProtectedRoute roles={PATIENT_ROLES}>{lazyPage(AgentExecutionPage)}</ProtectedRoute>} />
      <Route path="orchestrations" element={<ProtectedRoute roles={PATIENT_ROLES}>{lazyPage(OrchestrationPage)}</ProtectedRoute>} />
      <Route path="orchestrations/history" element={<ProtectedRoute roles={PATIENT_ROLES}>{lazyPage(OrchestrationHistoryPage)}</ProtectedRoute>} />
      <Route path="orchestrations/:id" element={<ProtectedRoute roles={PATIENT_ROLES}>{lazyPage(OrchestrationDetailPage)}</ProtectedRoute>} />
      <Route path="care-workflow" element={<ProtectedRoute roles={PATIENT_ROLES}><CareWorkflowPage /></ProtectedRoute>} />
      <Route path="ml/approval" element={<ProtectedRoute roles={['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST']}><ModelApprovalPage /></ProtectedRoute>} />
      <Route path="monitoring/data" element={<ProtectedRoute roles={TRUSTGUARD_ROLES}><MonitoringPage key="data" /></ProtectedRoute>} />
      <Route path="monitoring/models" element={<ProtectedRoute roles={ML_ROLES}><MonitoringPage key="models" /></ProtectedRoute>} />
      <Route path="monitoring/audit" element={<ProtectedRoute roles={['ADMIN']}><MonitoringPage key="audit" /></ProtectedRoute>} />
      <Route path="profile" element={<ProfilePage />} />
    </Route></Route>
    <Route path="*" element={<NotFoundPage />} />
  </Routes>;
}
