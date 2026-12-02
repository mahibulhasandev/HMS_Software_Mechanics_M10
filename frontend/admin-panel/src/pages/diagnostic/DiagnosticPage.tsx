import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, FileText, FlaskConical, RefreshCw, TestTube2, XCircle } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';

interface TestOrderItem {
  id: string;
  diagnostic_test: string;
  test_name: string;
  test_code: string;
  price_at_order: string;
  status: string;
  sample_collected_at: string | null;
}

interface TestOrder {
  id: string;
  patient: string;
  patient_name: string;
  patient_visit: string | null;
  visit_number: string | null;
  source_type: string;
  status: string;
  created_at: string;
  items: TestOrderItem[];
}

interface DiagnosticReport {
  id: string;
  test_order: string;
  report_number: string;
  summary: string;
  status: string;
  verified_at: string | null;
}

export const DiagnosticPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId } = useAuth();
  const [orders, setOrders] = useState<TestOrder[]>([]);
  const [reports, setReports] = useState<DiagnosticReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Result entry state
  const [resultItemId, setResultItemId] = useState('');
  const [paramName, setParamName] = useState('Hemoglobin');
  const [resultValue, setResultValue] = useState('13.8');
  const [unit, setUnit] = useState('g/dL');
  const [refRange, setRefRange] = useState('12.0-16.0');
  const [flag, setFlag] = useState('normal');

  // Report creation state
  const [reportOrderId, setReportOrderId] = useState('');
  const [reportSummary, setReportSummary] = useState('All diagnostic parameters reviewed.');

  const loadData = useCallback(async () => {
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [oRes, rRes] = await Promise.all([
        apiFetch<TestOrder[] | { results: TestOrder[] }>('/api/diagnostic/test-orders/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<DiagnosticReport[] | { results: DiagnosticReport[] }>('/api/diagnostic/diagnostic-reports/', { method: 'GET' }, { hospitalId: activeHospitalId }),
      ]);
      setOrders(unwrapList(oRes));
      setReports(unwrapList(rRes));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load diagnostic orders.');
    } finally {
      setLoading(false);
    }
  }, [activeHospitalId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCollectSample = async (itemId: string) => {
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/diagnostic/test-order-items/${itemId}/collect-sample/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Sample collected.');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to collect sample.');
    }
  };

  const handleUpdateItemStatus = async (itemId: string, status: 'completed' | 'cancelled') => {
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/diagnostic/test-order-items/${itemId}/`,
        {
          method: 'PATCH',
          body: JSON.stringify({ status }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Test item marked ${status}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update test item status.');
    }
  };

  const handleRecordResult = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !resultItemId) return;
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        '/api/diagnostic/test-results/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital_id: activeHospitalId,
            test_order_item: resultItemId,
            parameter_name: paramName,
            result_value: resultValue,
            unit,
            reference_range: refRange,
            flag,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Test result saved.');
      setResultItemId('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record test result.');
    }
  };

  const handleCreateReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !reportOrderId) return;
    setError(null);
    setSuccess(null);
    try {
      const reportNumber = `DR-${Date.now().toString().slice(-6)}`;
      await apiFetch(
        '/api/diagnostic/diagnostic-reports/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital_id: activeHospitalId,
            test_order: reportOrderId,
            report_number: reportNumber,
            summary: reportSummary,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Diagnostic report ${reportNumber} created.`);
      setReportOrderId('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create diagnostic report.');
    }
  };

  const handleReportAction = async (reportId: string, action: 'submit-for-verification' | 'verify') => {
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/diagnostic/diagnostic-reports/${reportId}/${action}/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setSuccess(action === 'verify' ? 'Report verified & released to patient history.' : 'Report submitted for verification.');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} report.`);
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Diagnostic & Laboratory"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Diagnostic Orders &amp; Reports</h2>
            <p className="text-[11px] text-[#77778b]">
              Collect samples, perform/decline tests, record results, and verify diagnostic reports.
            </p>
          </div>
          <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadData()}>
            Refresh
          </Button>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px]">
            <FlaskConical className="w-4 h-4 text-[#6d4aff]" />
            <span>Test Orders ({orders.length})</span>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading test orders...</div>
          ) : orders.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No diagnostic test orders found.</div>
          ) : (
            <div className="divide-y divide-[#eae8f1]">
              {orders.map((order) => (
                <div key={order.id} className="p-4 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-[12px]">
                      <span className="font-bold text-[#202033]">{order.patient_name || order.patient}</span>
                      <span className="text-[#77778b] ml-2">Visit: {order.visit_number || 'Standalone'}</span>
                      <span className="text-[#77778b] ml-2 font-mono text-[10px]">{order.id}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant={order.status === 'completed' ? 'active' : 'neutral'}>{order.status}</Badge>
                      <Button size="sm" variant="outline" onClick={() => setReportOrderId(order.id)}>
                        Draft Report
                      </Button>
                    </div>
                  </div>
                  <div className="grid grid-cols-1 gap-2">
                    {order.items.map((item) => (
                      <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 bg-[#f8f7fb] rounded-[8px] px-3 py-2 text-[12px]">
                        <div>
                          <span className="font-semibold">{item.test_name}</span>{' '}
                          <span className="text-[#77778b]">({item.test_code}) — {item.price_at_order}</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge variant={item.status === 'completed' ? 'active' : item.status === 'cancelled' ? 'suspended' : 'inactive'}>
                            {item.status}
                          </Badge>
                          {item.status === 'ordered' && (
                            <Button size="sm" variant="outline" icon={<TestTube2 className="w-3 h-3" />} onClick={() => void handleCollectSample(item.id)}>
                              Collect Sample
                            </Button>
                          )}
                          {item.status !== 'completed' && item.status !== 'cancelled' && (
                            <>
                              <Button size="sm" variant="outline" onClick={() => setResultItemId(item.id)}>
                                Enter Result
                              </Button>
                              <Button size="sm" variant="secondary" icon={<CheckCircle2 className="w-3 h-3" />} onClick={() => void handleUpdateItemStatus(item.id, 'completed')}>
                                Complete
                              </Button>
                              <Button size="sm" variant="outline" icon={<XCircle className="w-3 h-3" />} onClick={() => void handleUpdateItemStatus(item.id, 'cancelled')}>
                                Decline
                              </Button>
                            </>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {resultItemId && (
          <form onSubmit={handleRecordResult} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">Enter Lab Result for Item {resultItemId}</h3>
            <div className="grid grid-cols-1 sm:grid-cols-5 gap-2">
              <input required value={paramName} onChange={(e) => setParamName(e.target.value)} placeholder="Parameter" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input required value={resultValue} onChange={(e) => setResultValue(e.target.value)} placeholder="Value" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input value={unit} onChange={(e) => setUnit(e.target.value)} placeholder="Unit" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input value={refRange} onChange={(e) => setRefRange(e.target.value)} placeholder="Ref Range" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <select value={flag} onChange={(e) => setFlag(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="normal">Normal</option>
                <option value="high">High</option>
                <option value="low">Low</option>
                <option value="critical">Critical</option>
              </select>
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm">Save Result</Button>
              <Button size="sm" variant="outline" onClick={() => setResultItemId('')}>Cancel</Button>
            </div>
          </form>
        )}

        {reportOrderId && (
          <form onSubmit={handleCreateReport} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">Create Diagnostic Report for Order {reportOrderId}</h3>
            <input required value={reportSummary} onChange={(e) => setReportSummary(e.target.value)} placeholder="Report Summary" className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <div className="flex gap-2">
              <Button type="submit" size="sm">Create Report</Button>
              <Button size="sm" variant="outline" onClick={() => setReportOrderId('')}>Cancel</Button>
            </div>
          </form>
        )}

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px]">
            <FileText className="w-4 h-4 text-[#6d4aff]" />
            <span>Diagnostic Reports ({reports.length})</span>
          </div>
          {reports.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No diagnostic reports created yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Report #</th>
                    <th className="py-2.5 px-4">Summary</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {reports.map((r) => (
                    <tr key={r.id}>
                      <td className="py-2.5 px-4 font-mono font-semibold">{r.report_number}</td>
                      <td className="py-2.5 px-4">{r.summary}</td>
                      <td className="py-2.5 px-4"><Badge variant={r.status === 'verified' ? 'active' : 'neutral'}>{r.status}</Badge></td>
                      <td className="py-2.5 px-4 text-right space-x-2">
                        {r.status === 'draft' && (
                          <Button size="sm" variant="outline" onClick={() => void handleReportAction(r.id, 'submit-for-verification')}>
                            Submit for Verification
                          </Button>
                        )}
                        {r.status === 'ready_for_verification' && (
                          <Button size="sm" variant="secondary" onClick={() => void handleReportAction(r.id, 'verify')}>
                            Verify &amp; Release
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </DashboardLayout>
  );
};
