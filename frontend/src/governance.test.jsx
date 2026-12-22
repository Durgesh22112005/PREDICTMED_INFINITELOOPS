import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const { monitor, ml, http, auth } = vi.hoisted(() => ({ monitor: { data: vi.fn(), models: vi.fn(), auditLogs: vi.fn(), drift: vi.fn(), driftEvents: vi.fn() }, ml: { datasets: vi.fn() }, http: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, auth: { user: { id: 'admin', role: 'ADMIN' } } }));
vi.mock('./services/monitoringService.js', () => ({ monitoringService: monitor }));
vi.mock('./services/mlService.js', () => ({ mlService: ml }));
vi.mock('./services/apiClient.js', () => ({ default: http, getApiError: () => 'Synthetic request unavailable' }));
vi.mock('./context/AuthContext.jsx', () => ({ useAuth: () => auth }));
vi.mock('./services/patientService.js', () => ({ patientService: { list: vi.fn().mockResolvedValue({ total: 2, items: [{ id: 'p1', patient_reference: 'SYN-ONLY' }, { id: 'p2', patient_reference: 'SYN-SECOND' }] }) } }));
import { MonitoringPage } from './pages/MonitoringPage.jsx';
import { CareWorkflowPage } from './pages/CareWorkflowPage.jsx';
import { CareGapEvidence } from './pages/CareGapEvidence.jsx';

beforeEach(() => {
  vi.clearAllMocks();
  auth.user = { id: 'admin', role: 'ADMIN' };
  ml.datasets.mockResolvedValue([{ id: 'd1', name: 'Synthetic reference', version: '1', config: { feature_mapping: { egfr_latest: 'egfr' } } }]);
  monitor.models.mockResolvedValue({ status: 'NO_MODEL_OR_PREDICTION_RECORDS', model_versions: [], evaluation_history: [], prediction_distribution: {}, calibration_monitoring: { status: 'UNAVAILABLE', evaluations: [], reason: 'No calibration records' }, subgroup_evaluation: { status: 'UNAVAILABLE', evaluations: [] } });
  monitor.driftEvents.mockResolvedValue([]);
  monitor.auditLogs.mockResolvedValue([]);
  monitor.data.mockResolvedValue({ status: 'NO_DATA', patients: { total: 0 }, laboratory_data: { total_observations: 0, missing_required_analyte_status: 'NOT_CONFIGURED' }, freshness: { status: 'NOT_CONFIGURED' }, data_quality_trends: [], latest_feature_distributions: {} });
  http.get.mockImplementation((path) => Promise.resolve({ data: path === '/care-workflow/summary' ? { reviews: { PENDING: 1 }, care_gaps: {}, recent_decisions: [] } : path === '/review-cases' ? [{ id: 'c1', patient_id: 'p1', title: 'Synthetic review', status: 'PENDING' }] : path.endsWith('/evidence') ? {} : [] }));
  http.patch.mockResolvedValue({ data: {} }); http.post.mockResolvedValue({ data: {} });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const page = (path, child = <MonitoringPage />) => render(<MemoryRouter initialEntries={[path]}>{child}</MemoryRouter>);

it('shows measured empty and unconfigured data states', async () => {
  page('/monitoring/data'); await screen.findByText(/Data availability · NO_DATA/);
  expect(screen.getAllByText('NOT_CONFIGURED').length).toBeGreaterThan(0);
  expect(monitor.data).toHaveBeenCalled();
});
it('shows monitoring failures and supports retry', async () => {
  monitor.data.mockRejectedValueOnce(new Error('unavailable')); page('/monitoring/data');
  fireEvent.click(await screen.findByRole('button', { name: 'Try again' }));
  await screen.findByText(/Data availability · NO_DATA/);
});
it('filters audit records through the API', async () => {
  page('/monitoring/audit'); await screen.findByText('No records available.');
  fireEvent.change(screen.getByLabelText('Action'), { target: { value: 'review.created' } });
  fireEvent.change(screen.getByLabelText('Correlation ID'), { target: { value: 'synthetic-correlation' } });
  fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }));
  await waitFor(() => expect(monitor.auditLogs).toHaveBeenCalledWith({ action: 'review.created', correlation_id: 'synthetic-correlation', offset: 0, limit: 25 }));
});
it('submits a real mapped drift comparison and displays its recorded outcome', async () => {
  monitor.drift.mockResolvedValue({ status: 'NO_DISTRIBUTION_SHIFT_DETECTED', reference_count: 10, current_count: 8 });
  page('/monitoring/models'); await screen.findByText(/Model availability/);
  fireEvent.change(screen.getByLabelText(/Reference dataset/), { target: { value: 'd1' } });
  fireEvent.change(screen.getByLabelText(/Mapped feature/), { target: { value: 'egfr_latest' } });
  fireEvent.click(screen.getByRole('button', { name: 'Compare distribution' }));
  await screen.findByText('Distribution comparison recorded.');
  expect(monitor.drift).toHaveBeenCalledWith({ dataset_version_id: 'd1', feature_name: 'egfr_latest', alpha: 0.05 });
  expect(screen.getByText('NO_DISTRIBUTION_SHIFT_DETECTED')).toBeInTheDocument();
});
it('shows insufficient comparison prerequisites without success feedback', async () => {
  monitor.drift.mockRejectedValue(new Error('insufficient')); page('/monitoring/models'); await screen.findByText(/Model availability/);
  fireEvent.change(screen.getByLabelText(/Reference dataset/), { target: { value: 'd1' } });
  fireEvent.change(screen.getByLabelText(/Mapped feature/), { target: { value: 'egfr_latest' } });
  fireEvent.click(screen.getByRole('button', { name: 'Compare distribution' }));
  await screen.findByText('Synthetic request unavailable');
  expect(screen.queryByText('Distribution comparison recorded.')).not.toBeInTheDocument();
});
it('requires confirmation before an Admin records a clinical review decision', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  page('/care-workflow?patient=p1', <CareWorkflowPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Synthetic review · PENDING' }));
  const note = await screen.findByLabelText('Review note');
  await waitFor(() => expect(note).not.toBeDisabled());
  fireEvent.change(note, { target: { value: 'Human reviewed synthetic evidence' } });
  fireEvent.click(screen.getByRole('button', { name: 'IN REVIEW' }));
  expect(confirm).toHaveBeenCalled(); expect(http.patch).not.toHaveBeenCalled();
  confirm.mockReturnValue(true); fireEvent.click(screen.getByRole('button', { name: 'IN REVIEW' }));
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/review-cases/c1/status', { status: 'IN_REVIEW', note: 'Human reviewed synthetic evidence' }));
  await screen.findByText('Change saved successfully.');
});
it('hides clinical review decisions from Care Manager', async () => {
  auth.user = { id: 'care', role: 'CARE_MANAGER' }; page('/care-workflow?patient=p1', <CareWorkflowPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Synthetic review · PENDING' }));
  await screen.findByLabelText('Review note');
  expect(screen.queryByRole('button', { name: 'IN REVIEW' })).not.toBeInTheDocument();
  expect(screen.queryByLabelText('Assign clinical reviewer')).not.toBeInTheDocument();
});

it('gives repeated form fields unique label targets and retains required validation', async () => {
  const { Field } = await import('./components/common/Field.jsx');
  render(<><Field label="First note" name="note" required /><Field label="Second note" name="note" required /></>);
  const first = screen.getByLabelText(/First note/); const second = screen.getByLabelText(/Second note/);
  expect(first.id).not.toBe(second.id);
  expect(first).toBeRequired(); expect(second).toBeRequired();
});

it('clears patient records when the next patient request fails', async () => {
  const original = http.get.getMockImplementation();
  http.get.mockImplementation((path, options) => options?.params?.patient_id === 'p2' ? Promise.reject(new Error('offline')) : original(path, options));
  page('/care-workflow?patient=p1', <CareWorkflowPage />);
  const old = await screen.findByRole('button', { name: 'Synthetic review · PENDING' });
  await waitFor(() => expect(old).not.toBeDisabled());
  fireEvent.change(screen.getByLabelText('Patient'), { target: { value: 'p2' } });
  await screen.findByText('Synthetic request unavailable');
  expect(screen.queryByRole('button', { name: 'Synthetic review · PENDING' })).not.toBeInTheDocument();
});

it('clears old case evidence and blocks decisions after replacement evidence fails', async () => {
  let rejectEvidence;
  const second = new Promise((resolve, reject) => { rejectEvidence = reject; });
  http.get.mockImplementation((path) => {
    if (path === '/review-cases') return Promise.resolve({ data: ['c1', 'c2'].map((id) => ({ id, patient_id: 'p1', title: id, status: 'PENDING' })) });
    if (path === '/review-cases/c1/evidence') return Promise.resolve({ data: { timeline: [{ id: 'l1', test_name: 'OLD_CASE_ONLY', value: 50, unit: 'QA' }] } });
    if (path === '/review-cases/c2/evidence') return second;
    return Promise.resolve({ data: path === '/care-workflow/summary' ? {} : [] });
  });
  page('/care-workflow?patient=p1', <CareWorkflowPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'c1 · PENDING' }));
  const evidenceToggle = await screen.findByText('Review source evidence'); fireEvent.click(evidenceToggle);
  await screen.findAllByText(/OLD_CASE_ONLY/);
  fireEvent.click(screen.getByRole('button', { name: 'c2 · PENDING' }));
  expect(screen.queryAllByText(/OLD_CASE_ONLY/)).toHaveLength(0);
  rejectEvidence(new Error('unavailable')); await screen.findByText('Synthetic request unavailable');
  fireEvent.change(screen.getByLabelText('Review note'), { target: { value: 'Must wait for matching evidence' } });
  expect(screen.getByRole('button', { name: 'IN REVIEW' })).toBeDisabled();
});

it('opens an older care gap directly even when it is outside the patient page', async () => {
  http.get.mockImplementation((path, options) => {
    if (path === '/care-gaps') return Promise.resolve({ data: options?.params?.patient_id ? [] : [{ id: 'older-gap', patient_id: 'p1', description: 'Older queue target', status: 'OPEN' }] });
    if (path === '/care-gaps/older-gap') return Promise.resolve({ data: { id: 'older-gap', patient_id: 'p1', description: 'Older queue target', status: 'OPEN', approval_status: 'PENDING', recommended_actions: [] } });
    return Promise.resolve({ data: path === '/care-workflow/summary' ? {} : [] });
  });
  page('/care-workflow', <CareWorkflowPage />);
  fireEvent.change(screen.getByLabelText('Queue', { exact: true }), { target: { value: 'care-gaps' } });
  const open = await screen.findByRole('button', { name: 'Open record' });
  await waitFor(() => expect(open).not.toBeDisabled()); fireEvent.click(open);
  await screen.findByRole('article', { name: 'Selected care gap' });
  expect(http.get).toHaveBeenCalledWith('/care-gaps/older-gap');
  expect(screen.getByText('Selected care gap: older-gap')).toBeInTheDocument();
});

it('allows clearing a reviewer and shows Admin assignment options', async () => {
  http.get.mockImplementation((path) => Promise.resolve({ data: path === '/review-cases' ? [{ id: 'c1', title: 'Assigned case', status: 'PENDING', assigned_reviewer_id: 'admin' }] : path.endsWith('/care-team') ? [{ id: 'admin', full_name: 'Admin reviewer', role: 'ADMIN' }] : path.endsWith('/evidence') ? {} : path === '/care-workflow/summary' ? {} : [] }));
  page('/care-workflow?patient=p1', <CareWorkflowPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Assigned case · PENDING' }));
  const selector = await screen.findByLabelText('Assign clinical reviewer');
  await waitFor(() => expect(selector).not.toBeDisabled());
  expect(screen.getByRole('option', { name: 'Admin reviewer' })).toBeInTheDocument();
  fireEvent.change(selector, { target: { value: '' } });
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/review-cases/c1/assign', { reviewer_id: null }));
  expect(screen.getByText('Case reference: c1')).toBeInTheDocument();
});

it('loads care-gap evidence on demand and retries failed access requests', async () => {
  http.get.mockRejectedValueOnce(new Error('unavailable')).mockResolvedValue({ data: { evidence_type: 'lab_result', evidence_ref: 'lab-qa', record: { id: 'lab-qa', test_name: 'SYNTHETIC_EGFR', value: 52 } } });
  render(<CareGapEvidence id="gap-qa" />);
  expect(http.get).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'View care-gap evidence' }));
  await screen.findByRole('alert'); fireEvent.click(screen.getByRole('button', { name: 'Retry evidence' }));
  await screen.findByText('SYNTHETIC_EGFR');
  expect(http.get).toHaveBeenCalledWith('/care-gaps/gap-qa/evidence');
  fireEvent.click(screen.getByRole('button', { name: 'Hide care-gap evidence' }));
  expect(screen.queryByText('SYNTHETIC_EGFR')).not.toBeInTheDocument();
});
