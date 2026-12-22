import { beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';

const { http, authState } = vi.hoisted(() => ({
  http: { get: vi.fn(), post: vi.fn() },
  authState: { user: null, loading: false, expireSession: vi.fn() },
}));

vi.mock('./services/apiClient.js', () => ({
  default: http,
  setUnauthorizedHandler: vi.fn(),
}));
vi.mock('./context/AuthContext.jsx', () => ({ useAuth: () => authState }));

import { trustGuardService } from './services/trustGuardService.js';
import { intelligenceService } from './services/intelligenceService.js';
import { mlService } from './services/mlService.js';
import { ProtectedRoute } from './components/common/ProtectedRoute.jsx';

function renderRoleRoute(role, permittedRoles) {
  authState.user = { id: 'synthetic-user', role };
  authState.loading = false;
  return render(
    <MemoryRouter initialEntries={['/workspace']}>
      <Routes>
        <Route path="/workspace" element={<ProtectedRoute roles={permittedRoles}><div>Protected workspace</div></ProtectedRoute>} />
        <Route path="/unauthorized" element={<div>Access denied</div>} />
        <Route path="/login" element={<div>Sign in required</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  cleanup();
  authState.user = null;
  authState.loading = false;
  http.get.mockResolvedValue({ data: [] });
  http.post.mockResolvedValue({ data: { status: 'ok' } });
});

describe('Phase 2 API clients', () => {
  it('sends TrustGuard validation, filters, and corrections to supported routes', async () => {
    await trustGuardService.validate('patient-1');
    await trustGuardService.issues('open');
    await trustGuardService.correct('quarantine-1', { test_value: '42' });

    expect(http.post).toHaveBeenNthCalledWith(1, '/trustguard/validate', null, { params: { patient_id: 'patient-1' } });
    expect(http.get).toHaveBeenCalledWith('/trustguard/issues', { params: { status_filter: 'open' } });
    expect(http.post).toHaveBeenNthCalledWith(2, '/trustguard/quarantine/quarantine-1/correct', { test_value: '42' });
  });

  it('sends patient intelligence and prediction requests using the backend patient_id contract', async () => {
    await intelligenceService.timeline('patient-2');
    await intelligenceService.features('patient-2');
    await intelligenceService.predict('patient-2');
    await intelligenceService.prediction('prediction-3');
    await intelligenceService.explanation('prediction-3');

    expect(http.get).toHaveBeenCalledWith('/intelligence/patients/patient-2/timeline');
    expect(http.post).toHaveBeenCalledWith('/intelligence/patients/patient-2/features');
    expect(http.post).toHaveBeenCalledWith('/ml/predictions', { patient_id: 'patient-2' });
    expect(http.get).toHaveBeenCalledWith('/ml/predictions/prediction-3');
    expect(http.get).toHaveBeenCalledWith('/ml/predictions/prediction-3/explanation', { timeout: 120000 });
  });

  it('uses supported ML dataset, training, registry, and evaluation routes', async () => {
    await mlService.createDataset({ name: 'synthetic-only', version: '1' });
    await mlService.train({ algorithm: 'logistic_regression' });
    await mlService.models();
    await mlService.evaluations();

    expect(http.post).toHaveBeenCalledWith('/ml/datasets', { name: 'synthetic-only', version: '1' });
    expect(http.post).toHaveBeenCalledWith('/ml/train', { algorithm: 'logistic_regression' });
    expect(http.get).toHaveBeenCalledWith('/ml/models');
    expect(http.get).toHaveBeenCalledWith('/ml/evaluations');
  });
});

describe('Phase 2 role boundaries', () => {
  it.each([
    ['ADMIN', ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'], true],
    ['CLINICAL_REVIEWER', ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'], true],
    ['DATA_ANALYST', ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'], true],
    ['CARE_MANAGER', ['ADMIN', 'CLINICAL_REVIEWER', 'DATA_ANALYST'], false],
    ['ADMIN', ['ADMIN', 'DATA_ANALYST'], true],
    ['DATA_ANALYST', ['ADMIN', 'DATA_ANALYST'], true],
    ['CLINICAL_REVIEWER', ['ADMIN', 'DATA_ANALYST'], false],
    ['CARE_MANAGER', ['ADMIN', 'DATA_ANALYST'], false],
    ['CARE_MANAGER', ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'], true],
    ['DATA_ANALYST', ['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER'], false],
  ])('%s is %s for roles %j', (role, permittedRoles, allowed) => {
    renderRoleRoute(role, permittedRoles);
    expect(screen.queryByText(allowed ? 'Protected workspace' : 'Access denied')).toBeInTheDocument();
  });
});
