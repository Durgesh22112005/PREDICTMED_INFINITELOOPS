import { Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '../components/common/ProtectedRoute.jsx';
import { AppLayout } from '../components/layout/AppLayout.jsx';
import { LoginPage } from '../pages/auth/LoginPage.jsx';
import { RegisterPage } from '../pages/auth/RegisterPage.jsx';
import { DashboardPage } from '../pages/dashboard/DashboardPage.jsx';
import { PatientsPage } from '../pages/patients/PatientsPage.jsx';
import { PatientFormPage } from '../pages/patients/PatientFormPage.jsx';
import { PatientDetailPage } from '../pages/patients/PatientDetailPage.jsx';
import { LaboratoryPage } from '../pages/laboratory/LaboratoryPage.jsx';
import { CsvUploadPage } from '../pages/laboratory/CsvUploadPage.jsx';
import { BatchesPage, BatchDetailPage } from '../pages/laboratory/BatchesPage.jsx';
import { ProfilePage } from '../pages/ProfilePage.jsx';
import { UsersPage } from '../pages/UsersPage.jsx';
import { UnauthorizedPage, NotFoundPage } from '../pages/StatusPages.jsx';

const PATIENT_ROLES = ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'];
const LAB_READ = ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'];
const LAB_WRITE = ['ADMIN', 'CLINICAL_REVIEWER'];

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
      <Route path="patients/:id" element={<ProtectedRoute roles={PATIENT_ROLES}><PatientDetailPage /></ProtectedRoute>} />
      <Route path="laboratory" element={<ProtectedRoute roles={LAB_READ}><LaboratoryPage /></ProtectedRoute>} />
      <Route path="laboratory/upload" element={<ProtectedRoute roles={LAB_WRITE}><CsvUploadPage /></ProtectedRoute>} />
      <Route path="laboratory/batches" element={<ProtectedRoute roles={LAB_WRITE}><BatchesPage /></ProtectedRoute>} />
      <Route path="laboratory/batches/:id" element={<ProtectedRoute roles={LAB_WRITE}><BatchDetailPage /></ProtectedRoute>} />
      <Route path="users" element={<ProtectedRoute roles={['ADMIN']}><UsersPage /></ProtectedRoute>} />
      <Route path="profile" element={<ProfilePage />} />
    </Route></Route>
    <Route path="*" element={<NotFoundPage />} />
  </Routes>;
}
