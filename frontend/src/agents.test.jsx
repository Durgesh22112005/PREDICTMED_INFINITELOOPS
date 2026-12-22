import { beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';

const { service, patientService, auth, http } = vi.hoisted(() => ({
  service: Object.fromEntries(['definitions', 'history', 'execute', 'execution', 'executionEvidence', 'retry', 'orchestrate', 'orchestrations', 'orchestration', 'orchestrationEvidence'].map((name) => [name, vi.fn()])),
  patientService: { list: vi.fn() }, auth: { user: { role: 'CLINICAL_REVIEWER' } }, http: { get: vi.fn(), post: vi.fn() },
}));
vi.mock('./services/agentService.js', () => ({ agentService: service }));
vi.mock('./services/patientService.js', () => ({ patientService }));
vi.mock('./context/AuthContext.jsx', () => ({ useAuth: () => auth }));
vi.mock('./services/apiClient.js', () => ({ default: http, setUnauthorizedHandler: vi.fn(), getApiError: (err) => err.message }));

import { AgentDashboard, AgentRunPage, AgentExecutionPage, OrchestrationPage, OrchestrationDetailPage, OrchestrationHistoryPage } from './pages/agents/AgentWorkspaces.jsx';
import { ProtectedRoute } from './components/common/ProtectedRoute.jsx';

const definitions = ['data_quality', 'trend_shift', 'feature_selection', 'model_evaluation', 'explanation', 'review_prioritization'].map((code) => ({ code, name: code.replaceAll('_', ' '), responsibility: 'Synthetic test agent', is_active: true }));
const execution = { id: 'execution-1', status: 'UNAVAILABLE', started_at: '2026-01-01T00:00:00Z', completed_at: '2026-01-01T00:00:01Z', duration_ms: 1000, attempt_count: 1, input_data: {}, output_data: { summary: 'No approved model available', limitations: ['No metrics fabricated'], human_review_required: true }, error_details: {}, retryable: false };

beforeEach(() => {
  cleanup(); vi.clearAllMocks();
  auth.user = { role: 'CLINICAL_REVIEWER' };
  service.definitions.mockResolvedValue(definitions);
  service.history.mockResolvedValue([]);
  service.execution.mockResolvedValue(execution);
  service.executionEvidence.mockResolvedValue([]);
  service.orchestrations.mockResolvedValue([]);
  patientService.list.mockResolvedValue({ items: [{ id: 'patient-1', patient_reference: 'SYN-QA-01' }], pages: 1 });
});

it('renders all six registered agents with actual empty history states', async () => {
  render(<MemoryRouter><AgentDashboard /></MemoryRouter>);
  expect(await screen.findAllByRole('link', { name: 'Run Agent' })).toHaveLength(6);
  expect(screen.getAllByText(/No execution returned/)).toHaveLength(6);
});

it('runs an agent with the selected patient and navigates to persisted execution details', async () => {
  service.execute.mockResolvedValue({ id: 'new-execution' });
  render(<MemoryRouter initialEntries={['/agents/run']}><Routes><Route path="/agents/run" element={<AgentRunPage />} /><Route path="/agent-executions/:id" element={<div>Saved execution detail</div>} /></Routes></MemoryRouter>);
  await screen.findByRole('option', { name: 'SYN-QA-01' });
  fireEvent.change(screen.getByRole('combobox', { name: /^Patient/ }), { target: { value: 'patient-1' } });
  await waitFor(() => expect(screen.getByRole('button', { name: 'Start execution' })).not.toBeDisabled());
  fireEvent.click(screen.getByRole('button', { name: 'Start execution' }));
  await screen.findByText('Saved execution detail');
  expect(service.execute).toHaveBeenCalledWith('data_quality', { patient_id: 'patient-1', idempotency_key: expect.any(String) });
});

it('shows unavailable evidence without offering an invalid retry', async () => {
  render(<MemoryRouter initialEntries={['/agent-executions/execution-1']}><Routes><Route path="/agent-executions/:id" element={<AgentExecutionPage />} /></Routes></MemoryRouter>);
  await screen.findByText('No approved model available');
  expect(screen.getByText('No metrics fabricated')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Retry execution' })).not.toBeInTheDocument();
});

it('retries a failed retryable execution and opens the returned attempt', async () => {
  service.execution.mockResolvedValue({ ...execution, status: 'FAILED', retryable: true, error_details: { error_type: 'TimeoutError' } });
  service.retry.mockResolvedValue({ id: 'retry-2' });
  render(<MemoryRouter initialEntries={['/agent-executions/execution-1']}><Routes><Route path="/agent-executions/:id" element={<AgentExecutionPage />} /><Route path="/agent-executions/retry-2" element={<div>Retry attempt saved</div>} /></Routes></MemoryRouter>);
  fireEvent.click(await screen.findByRole('button', { name: 'Retry execution' }));
  await screen.findByText('Retry attempt saved');
  expect(service.retry).toHaveBeenCalledWith('execution-1');
});

it('displays ordered unavailable and skipped orchestration steps and review handoff', async () => {
  service.orchestration.mockResolvedValue({ id: 'run-1', patient_id: 'patient-1', status: 'COMPLETED', workflow_version: '1.1', started_at: '2026-01-01T00:00:00Z', duration_ms: 12, summary: {}, steps: [{ id: 's1', code: 'model_evaluation', status: 'UNAVAILABLE', dependencies: [], reason: 'No approved model', duration_ms: 1 }, { id: 's2', code: 'prediction', status: 'SKIPPED', dependencies: ['model_evaluation'], reason: 'Model prerequisite unavailable', duration_ms: null }], decision: { priority: 'REVIEW', rationale: ['Human attention required'] } });
  service.orchestrationEvidence.mockResolvedValue([]);
  render(<MemoryRouter initialEntries={['/orchestrations/run-1']}><Routes><Route path="/orchestrations/:id" element={<OrchestrationDetailPage />} /></Routes></MemoryRouter>);
  await screen.findByText('No approved model');
  expect(screen.getByText('Model prerequisite unavailable')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Request human review' })).toHaveAttribute('href', '/care-workflow?patient=patient-1&orchestration=run-1');
});

it('paginates orchestration history using backend offsets', async () => {
  service.orchestrations.mockResolvedValue(Array.from({ length: 10 }, (_, i) => ({ id: `run-${i}`, patient_reference: 'SYN-QA-01', status: 'COMPLETED', started_at: '2026-01-01T00:00:00Z', summary: { steps: [] } })));
  render(<MemoryRouter><OrchestrationHistoryPage /></MemoryRouter>);
  await screen.findAllByRole('link', { name: 'View details' });
  fireEvent.click(screen.getByRole('button', { name: 'Next', exact: true }));
  await waitFor(() => expect(service.orchestrations).toHaveBeenLastCalledWith({ patient_id: undefined, offset: 10, limit: 10 }));
});

it('shows the run identifier and persisted failed-run step counts', async () => {
  service.orchestrations.mockResolvedValue([{ id: 'failed-run-qa', patient_reference: 'SYN-QA-01', status: 'FAILED', started_at: '2026-01-01T00:00:00Z', summary: { steps: [{ status: 'COMPLETED' }, { status: 'COMPLETED_WITH_LIMITATIONS' }, { status: 'SKIPPED' }, { status: 'FAILED' }, { status: 'GATE_FAILED' }] } }]);
  render(<MemoryRouter><OrchestrationHistoryPage /></MemoryRouter>);
  await screen.findByRole('cell', { name: 'failed-run-qa' });
  expect(screen.getByRole('columnheader', { name: 'Run ID' })).toBeInTheDocument();
  const row = screen.getByRole('row', { name: /failed-run-qa/ });
  expect(row.textContent).toContain('FAILED');
  expect(row.querySelectorAll('td')[4].textContent).toBe('2');
  expect(row.querySelectorAll('td')[5].textContent).toBe('1');
  expect(row.querySelectorAll('td')[6].textContent).toBe('2');
});

it('explains the prediction restriction for Care Managers', () => {
  auth.user = { role: 'CARE_MANAGER' };
  render(<MemoryRouter><OrchestrationPage /></MemoryRouter>);
  expect(screen.getByText(/A new prediction requires a Clinical Reviewer/)).toBeInTheDocument();
});

it('blocks the Data Analyst from an agent workspace route', async () => {
  auth.user = { role: 'DATA_ANALYST' };
  render(<MemoryRouter initialEntries={['/agents']}><Routes><Route path="/agents" element={<ProtectedRoute roles={['ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER']}><AgentDashboard /></ProtectedRoute>} /><Route path="/unauthorized" element={<div>Agent access denied</div>} /></Routes></MemoryRouter>);
  expect(await screen.findByText('Agent access denied')).toBeInTheDocument();
  expect(service.definitions).not.toHaveBeenCalled();
});

it('uses supported backend execution, evidence, retry and pagination contracts', async () => {
  const { agentService } = await vi.importActual('./services/agentService.js');
  http.get.mockResolvedValue({ data: [] }); http.post.mockResolvedValue({ data: execution });
  await agentService.execute('data_quality', { patient_id: 'patient-1' });
  await agentService.history('trend_shift', { offset: 10, limit: 10 });
  await agentService.retry('execution-1');
  await agentService.orchestrationEvidence('run-1');
  expect(http.post).toHaveBeenCalledWith('/agents/data_quality/execute', { patient_id: 'patient-1' }, { timeout: 120000 });
  expect(http.get).toHaveBeenCalledWith('/agents/trend_shift/history', { params: { offset: 10, limit: 10 } });
  expect(http.post).toHaveBeenCalledWith('/agent-executions/execution-1/retry', null, { timeout: 120000 });
  expect(http.get).toHaveBeenCalledWith('/orchestrations/run-1/evidence');
});
