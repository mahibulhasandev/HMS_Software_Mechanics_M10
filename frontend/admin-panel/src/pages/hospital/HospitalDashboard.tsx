import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, RefreshCw, RotateCcw, Search, ShieldAlert } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch } from '../../services/apiClient';

interface WorkflowReportSummary {
  hospital_id: string;
  date: string;
  patients: { total: number };
  appointments_today: {
    total: number;
    pending: number;
    confirmed: number;
    checked_in: number;
    completed: number;
    cancelled: number;
    no_show: number;
  };
  patient_visits: {
    active: number;
    registered: number;
    in_progress: number;
    completed: number;
    cancelled: number;
  };
  workflow_tasks: {
    pending: number;
    ready: number;
    in_progress: number;
    blocked: number;
    completed: number;
    cancelled: number;
    failed: number;
    by_department: Array<{
      department_type: string;
      pending: number;
      ready: number;
      in_progress: number;
      blocked: number;
      completed: number;
      cancelled: number;
      failed: number;
    }>;
  };
  failed_events_count: number;
}

interface FailedEventItem {
  id: string;
  event_type: string;
  workflow_id: string | null;
  source_department: string;
  attempts: number;
  last_error: string;
  created_at: string;
}

interface VisitWorkflowDetail {
  id: string;
  patient_visit_id: string;
  patient_visit_status: string;
  status: string;
  tasks: Array<{
    id: string;
    department_type: string;
    task_type: string;
    title: string;
    status: string;
    is_required: boolean;
  }>;
}

export const HospitalDashboard: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId } = useAuth();
  const [summary, setSummary] = useState<WorkflowReportSummary | null>(null);
  const [failedEvents, setFailedEvents] = useState<FailedEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const [visitLookupId, setVisitLookupId] = useState('');
  const [visitWorkflow, setVisitWorkflow] = useState<VisitWorkflowDetail | null>(null);
  const [overrideReason, setOverrideReason] = useState('');
  const [actingId, setActingId] = useState<string | null>(null);

  const activeHospitalIdRef = useRef<string | null>(activeHospitalId);
  const loadSeqRef = useRef(0);
  const lookupSeqRef = useRef(0);

  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
    loadSeqRef.current += 1;
    lookupSeqRef.current += 1;
    setSummary(null);
    setFailedEvents([]);
    setVisitLookupId('');
    setVisitWorkflow(null);
    setOverrideReason('');
    setActingId(null);
    setError(null);
    setActionMessage(null);
  }, [activeHospitalId]);

  const loadDashboard = useCallback(async () => {
    const reqSeq = ++loadSeqRef.current;
    const reqHospitalId = activeHospitalId;
    if (!reqHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [sumRes, failRes] = await Promise.all([
        apiFetch<WorkflowReportSummary>('/api/workflow/reports/summary/', { method: 'GET' }, { hospitalId: reqHospitalId }),
        apiFetch<FailedEventItem[]>('/api/workflow/reports/failed-events/', { method: 'GET' }, { hospitalId: reqHospitalId }),
      ]);
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setSummary(sumRes);
      setFailedEvents(failRes);
    } catch (err) {
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to load hospital dashboard.');
    } finally {
      if (reqSeq === loadSeqRef.current && activeHospitalIdRef.current === reqHospitalId) {
        setLoading(false);
      }
    }
  }, [activeHospitalId]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const handleRetryEvent = async (eventId: string) => {
    if (actingId) return;
    setActingId(eventId);
    setActionMessage(null);
    try {
      await apiFetch(`/api/workflow/events/${eventId}/retry/`, { method: 'POST' }, { hospitalId: activeHospitalId });
      setActionMessage(`Retried workflow event ${eventId}.`);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to retry workflow event.');
    } finally {
      setActingId(null);
    }
  };

  const handleInspectVisitWorkflow = async (e: React.FormEvent) => {
    e.preventDefault();
    const reqHospitalId = activeHospitalId;
    if (!visitLookupId.trim() || !reqHospitalId) return;
    const reqSeq = ++lookupSeqRef.current;
    setError(null);
    setActionMessage(null);
    try {
      const wf = await apiFetch<VisitWorkflowDetail>(
        `/api/workflow/visits/${visitLookupId.trim()}/`,
        { method: 'GET' },
        { hospitalId: reqHospitalId }
      );
      if (reqSeq !== lookupSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setVisitWorkflow(wf);
    } catch (err) {
      if (reqSeq !== lookupSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setVisitWorkflow(null);
      setError(err instanceof Error ? err.message : 'Workflow not found for visit.');
    }
  };

  const handleUnblockTask = async (taskId: string) => {
    if (actingId) return;
    if (!overrideReason.trim()) {
      setError('Please enter an override reason before unblocking or force-completing.');
      return;
    }
    setActingId(taskId);
    setError(null);
    try {
      await apiFetch(
        `/api/workflow/tasks/${taskId}/unblock/`,
        { method: 'POST', body: JSON.stringify({ reason: overrideReason.trim() }) },
        { hospitalId: activeHospitalId }
      );
      setActionMessage('Task unblocked with audited reason.');
      const wf = await apiFetch<VisitWorkflowDetail>(
        `/api/workflow/visits/${visitLookupId.trim()}/`,
        { method: 'GET' },
        { hospitalId: activeHospitalId }
      );
      setVisitWorkflow(wf);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to unblock task.');
    } finally {
      setActingId(null);
    }
  };

  const handleForceComplete = async () => {
    if (actingId) return;
    if (!visitWorkflow || !overrideReason.trim()) {
      setError('Please enter an override reason before force-completing workflow.');
      return;
    }
    setActingId('force-complete');
    setError(null);
    try {
      const updated = await apiFetch<VisitWorkflowDetail>(
        `/api/workflow/workflows/${visitWorkflow.id}/force-complete/`,
        { method: 'POST', body: JSON.stringify({ reason: overrideReason.trim() }) },
        { hospitalId: activeHospitalId }
      );
      setVisitWorkflow(updated);
      setActionMessage('Workflow force-completed with audit record.');
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to force-complete workflow.');
    } finally {
      setActingId(null);
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Hospital Operations & Workflow"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-[#202033] text-[20px] font-bold">Hospital Management Overview</h2>
            <p className="text-[#77778b] text-[11px]">
              Real-time operational metrics, department task status, and workflow recovery.
            </p>
          </div>
          <Button
            variant="outline"
            icon={<RefreshCw className="w-3.5 h-3.5" />}
            onClick={() => void loadDashboard()}
            disabled={loading}
          >
            Refresh
          </Button>
        </div>

        {actionMessage && (
          <div className="p-3 rounded-[9px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px] font-medium">
            {actionMessage}
          </div>
        )}
        {error && (
          <div className="p-3 rounded-[9px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px] font-medium">
            {error}
          </div>
        )}

        {/* Summary KPI Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <p className="text-[11px] text-[#77778b]">Total Patients</p>
            <p className="text-[22px] font-bold text-[#202033] mt-1">
              {loading ? '—' : summary?.patients.total ?? 0}
            </p>
          </div>
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <p className="text-[11px] text-[#77778b]">Today&apos;s Appointments (Checked In)</p>
            <p className="text-[22px] font-bold text-[#202033] mt-1">
              {loading ? '—' : `${summary?.appointments_today.total ?? 0} (${summary?.appointments_today.checked_in ?? 0})`}
            </p>
          </div>
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <p className="text-[11px] text-[#77778b]">Active / Completed Visits</p>
            <p className="text-[22px] font-bold text-[#6d4aff] mt-1">
              {loading ? '—' : `${summary?.patient_visits.active ?? 0} / ${summary?.patient_visits.completed ?? 0}`}
            </p>
          </div>
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <p className="text-[11px] text-[#77778b]">Blocked Tasks / Failed Events</p>
            <p className="text-[22px] font-bold text-[#d95766] mt-1">
              {loading ? '—' : `${summary?.workflow_tasks.blocked ?? 0} / ${summary?.failed_events_count ?? 0}`}
            </p>
          </div>
        </div>

        {/* Department Task Breakdown */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-5 py-3.5 border-b border-[#eae8f1] font-bold text-[13px] text-[#202033]">
            Department Workflow Task Statistics
          </div>
          {!summary || summary.workflow_tasks.by_department.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">
              No workflow tasks recorded for this hospital yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Department</th>
                    <th className="py-2.5 px-4">Pending</th>
                    <th className="py-2.5 px-4">Ready</th>
                    <th className="py-2.5 px-4">In Progress</th>
                    <th className="py-2.5 px-4">Blocked</th>
                    <th className="py-2.5 px-4">Completed</th>
                    <th className="py-2.5 px-4">Cancelled</th>
                    <th className="py-2.5 px-4">Failed</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {summary.workflow_tasks.by_department.map((dept) => (
                    <tr key={dept.department_type}>
                      <td className="py-2.5 px-4 font-semibold capitalize text-[#202033]">
                        {dept.department_type}
                      </td>
                      <td className="py-2.5 px-4">{dept.pending}</td>
                      <td className="py-2.5 px-4">{dept.ready}</td>
                      <td className="py-2.5 px-4">{dept.in_progress}</td>
                      <td className="py-2.5 px-4 text-[#d95766] font-semibold">{dept.blocked}</td>
                      <td className="py-2.5 px-4 text-[#159b72] font-semibold">{dept.completed}</td>
                      <td className="py-2.5 px-4">{dept.cancelled}</td>
                      <td className="py-2.5 px-4">{dept.failed}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Failed Events & Management Override Lookup */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <div className="flex items-center gap-2 font-bold text-[13px] text-[#202033] mb-3">
              <AlertTriangle className="w-4 h-4 text-[#d95766]" />
              <span>Failed Workflow Events ({failedEvents.length})</span>
            </div>
            {failedEvents.length === 0 ? (
              <p className="text-[12px] text-[#77778b]">No failed workflow events.</p>
            ) : (
              <div className="space-y-2.5">
                {failedEvents.map((evt) => (
                  <div key={evt.id} className="p-3 rounded-[8px] border border-[#eae8f1] flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-[12px] font-semibold text-[#202033] truncate">{evt.event_type}</p>
                      <p className="text-[10px] text-[#d95766] truncate">{evt.last_error}</p>
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      icon={<RotateCcw className="w-3 h-3" />}
                      onClick={() => void handleRetryEvent(evt.id)}
                    >
                      Retry
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <div className="flex items-center gap-2 font-bold text-[13px] text-[#202033] mb-3">
              <ShieldAlert className="w-4 h-4 text-[#6d4aff]" />
              <span>Visit Workflow Monitor &amp; Audited Override</span>
            </div>
            <form onSubmit={handleInspectVisitWorkflow} className="flex gap-2 mb-3">
              <div className="relative flex-1">
                <Search className="w-3.5 h-3.5 text-[#77778b] absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={visitLookupId}
                  onChange={(e) => setVisitLookupId(e.target.value)}
                  placeholder="Enter PatientVisit UUID..."
                  className="w-full h-[36px] pl-8 pr-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                />
              </div>
              <Button type="submit" variant="primary">Inspect</Button>
            </form>

            {visitWorkflow && (
              <div className="space-y-2.5 pt-2 border-t border-[#eae8f1]">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="font-semibold">Workflow: {visitWorkflow.status}</span>
                  <Badge variant={visitWorkflow.patient_visit_status === 'completed' ? 'active' : 'inactive'}>
                    Visit: {visitWorkflow.patient_visit_status}
                  </Badge>
                </div>
                <input
                  type="text"
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  placeholder="Audit reason (required for unblock / force-complete)"
                  className="w-full h-[34px] px-3 rounded-[8px] border border-[#dad7e8] text-[11px]"
                />
                <div className="space-y-1.5">
                  {visitWorkflow.tasks.map((t) => (
                    <div key={t.id} className="flex items-center justify-between text-[11px] p-2 bg-[#f8f7fb] rounded-[6px]">
                      <span>{t.title} ({t.task_type}) — <strong>{t.status}</strong></span>
                      {(t.status === 'blocked' || t.status === 'failed' || t.status === 'pending') && (
                        <Button size="sm" variant="secondary" onClick={() => void handleUnblockTask(t.id)}>
                          Unblock
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
                {visitWorkflow.status === 'active' && (
                  <Button size="sm" variant="danger" onClick={() => void handleForceComplete()}>
                    Force Complete Workflow
                  </Button>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
};
