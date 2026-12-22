import { beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const { http, auth } = vi.hoisted(() => ({ http: { get: vi.fn(), post: vi.fn(), delete: vi.fn() }, auth: { user: { role: 'ADMIN' } } }));
vi.mock('./services/apiClient.js', () => ({ default: http, getApiError: () => 'Request failed' }));
vi.mock('./context/AuthContext.jsx', () => ({ useAuth: () => auth }));
vi.mock('./services/patientService.js', () => ({ patientService: { list: vi.fn().mockResolvedValue({ items: [{ id: 'patient-1', patient_reference: 'SYN-QA-202612-A01' }] }) } }));
import { ModelApprovalPage } from './pages/ModelApprovalPage.jsx';
import { CareWorkflowPage } from './pages/CareWorkflowPage.jsx';

beforeEach(() => {
  cleanup(); vi.clearAllMocks();
  http.get.mockResolvedValue({ data: [{ id: 'model-1', algorithm: 'logistic_regression', active: false, outcome: 'Synthetic outcome', horizon_days: 30, feature_version: '1.1', metrics: {} }] });
  http.post.mockResolvedValue({ data: { status: 'APPROVED' } });
});

it('shows the clinical model approval form only to a reviewer and submits the justification', async () => {
  auth.user = { role: 'CLINICAL_REVIEWER' }; render(<ModelApprovalPage />);
  const note = await screen.findByLabelText(/Model review justification/);
  fireEvent.change(note, { target: { value: 'Reviewed synthetic software evidence' } });
  fireEvent.click(screen.getByRole('button', { name: 'Approve and activate model' }));
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/ml/model-approval', { model_version_id: 'model-1', note: 'Reviewed synthetic software evidence' }));
});

it.each(['ADMIN', 'DATA_ANALYST'])('prevents %s from approving a model in the UI', async (role) => {
  auth.user = { role }; render(<ModelApprovalPage />);
  await screen.findByText(/logistic_regression/);
  expect(screen.queryByRole('button', { name: 'Approve and activate model' })).not.toBeInTheDocument();
});

it('disables review note entry while an assignment is saving', async () => {
  auth.user = { id: 'reviewer-1', role: 'CLINICAL_REVIEWER' };
  http.get.mockImplementation((path) => {
    if (path === '/review-cases') return Promise.resolve({ data: [{ id: 'case-1', title: 'Synthetic QA review', status: 'PENDING' }] });
    if (path.endsWith('/care-team')) return Promise.resolve({ data: [{ id: 'reviewer-1', full_name: 'QA Reviewer', role: 'CLINICAL_REVIEWER' }] });
    return Promise.resolve({ data: path.endsWith('/evidence') ? {} : [] });
  });
  let finishAssignment;
  http.post.mockImplementationOnce(() => new Promise((resolve) => { finishAssignment = resolve; }));
  render(<MemoryRouter initialEntries={['/care-workflow?patient=patient-1']}><CareWorkflowPage /></MemoryRouter>);
  fireEvent.click(await screen.findByRole('button', { name: 'Synthetic QA review · PENDING' }));
  const note = await screen.findByRole('textbox', { name: 'Review note' });
  await waitFor(() => expect(note).not.toBeDisabled());
  fireEvent.change(note, { target: { value: 'Draft clinical review note' } });
  fireEvent.change(screen.getByRole('combobox', { name: 'Assign clinical reviewer' }), { target: { value: 'reviewer-1' } });
  await waitFor(() => expect(note).toBeDisabled());
  finishAssignment({ data: {} });
  await waitFor(() => expect(note).not.toBeDisabled());
  expect(note).toHaveValue('Draft clinical review note');
});
