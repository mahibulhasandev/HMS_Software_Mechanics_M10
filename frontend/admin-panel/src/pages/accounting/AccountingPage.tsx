import React, { useCallback, useEffect, useState } from 'react';
import { CreditCard, FileSpreadsheet, Plus, RefreshCw } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';

interface AccountRecord {
  id: string;
  name: string;
  account_type: string;
  account_number: string;
  is_active: boolean;
}

interface InvoiceRecord {
  id: string;
  invoice_number: string;
  patient_id: string;
  patient_visit_id: string;
  subtotal: string;
  discount: string;
  total: string;
  amount_paid: string;
  outstanding_balance: string;
  status: string;
  items: Array<{ id: string; description: string; line_total: string }>;
  payments: Array<{ id: string; amount: string; method: string; status: string; paid_at: string }>;
}

interface VisitOption {
  id: string;
  visit_number: string;
}

interface DepartmentOption {
  id: string;
  name: string;
  department_type: string;
}

export const AccountingPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId } = useAuth();
  const [accounts, setAccounts] = useState<AccountRecord[]>([]);
  const [invoices, setInvoices] = useState<InvoiceRecord[]>([]);
  const [visits, setVisits] = useState<VisitOption[]>([]);
  const [departments, setDepartments] = useState<DepartmentOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [selectedVisitId, setSelectedVisitId] = useState('');
  const [discount, setDiscount] = useState('0.00');

  // Charge posting
  const [activeInvoiceId, setActiveInvoiceId] = useState<string | null>(null);
  const [chargeType, setChargeType] = useState<'consultation' | 'diagnostic' | 'pharmacy'>('consultation');
  const [sourceRecordId, setSourceRecordId] = useState('');
  const [departmentId, setDepartmentId] = useState('');

  // Payment recording
  const [paymentInvoice, setPaymentInvoice] = useState<InvoiceRecord | null>(null);
  const [accountId, setAccountId] = useState('');
  const [payAmount, setPayAmount] = useState('');
  const [payMethod, setPayMethod] = useState<'cash' | 'card' | 'bank_transfer' | 'mobile_wallet'>('cash');
  const [referenceNo, setReferenceNo] = useState('');

  const loadData = useCallback(async () => {
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [aRes, iRes, vRes, dRes] = await Promise.all([
        apiFetch<AccountRecord[]>('/api/accounting/accounts/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<InvoiceRecord[]>('/api/accounting/invoices/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<VisitOption[] | { results: VisitOption[] }>('/api/patient-visits/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<DepartmentOption[] | { results: DepartmentOption[] }>('/api/departments/', { method: 'GET' }, { hospitalId: activeHospitalId }),
      ]);
      setAccounts(aRes);
      if (aRes.length > 0 && !accountId) setAccountId(aRes[0].id);
      setInvoices(iRes);
      setVisits(unwrapList(vRes));
      const depts = unwrapList(dRes);
      setDepartments(depts);
      if (depts.length > 0 && !departmentId) setDepartmentId(depts[0].id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load accounting records.');
    } finally {
      setLoading(false);
    }
  }, [activeHospitalId, accountId, departmentId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateInvoice = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !selectedVisitId) return;
    setError(null);
    setSuccess(null);
    try {
      const res = await apiFetch<InvoiceRecord>(
        '/api/accounting/invoices/',
        {
          method: 'POST',
          body: JSON.stringify({ patient_visit_id: selectedVisitId, discount }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Invoice ${res.invoice_number} ready.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create invoice.');
    }
  };

  const handleIssueInvoice = async (invoiceId: string) => {
    setError(null);
    setSuccess(null);
    try {
      const res = await apiFetch<InvoiceRecord>(
        `/api/accounting/invoices/${invoiceId}/issue/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Invoice ${res.invoice_number} issued (${res.status}).`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to issue invoice.');
    }
  };

  const handlePostCharge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !activeInvoiceId || !sourceRecordId || !departmentId) return;
    setError(null);
    setSuccess(null);
    const keyMap = {
      consultation: 'consultation_id',
      diagnostic: 'test_order_id',
      pharmacy: 'medicine_sale_id',
    };
    try {
      await apiFetch(
        `/api/accounting/invoices/${activeInvoiceId}/charges/${chargeType}/`,
        {
          method: 'POST',
          body: JSON.stringify({
            [keyMap[chargeType]]: sourceRecordId.trim(),
            department_id: departmentId,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Posted ${chargeType} charge to invoice.`);
      setSourceRecordId('');
      setActiveInvoiceId(null);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to post charge.');
    }
  };

  const handleRecordPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !paymentInvoice || !accountId) return;
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/accounting/invoices/${paymentInvoice.id}/payments/`,
        {
          method: 'POST',
          body: JSON.stringify({
            account_id: accountId,
            amount: payAmount,
            method: payMethod,
            idempotency_key: crypto.randomUUID(),
            reference_no: referenceNo,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Payment of ${payAmount} recorded for ${paymentInvoice.invoice_number}.`);
      setPaymentInvoice(null);
      setPayAmount('');
      setReferenceNo('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record payment.');
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Accounting & Billing"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Billing, Invoices &amp; Payments</h2>
            <p className="text-[11px] text-[#77778b]">
              Create visit invoices, post clinical charges, issue invoices, and record actual payments.
            </p>
          </div>
          <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadData()}>
            Refresh
          </Button>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        <form onSubmit={handleCreateInvoice} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <div className="sm:col-span-2">
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Patient Visit</label>
            <select required value={selectedVisitId} onChange={(e) => setSelectedVisitId(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="">Select PatientVisit...</option>
              {visits.map((v) => <option key={v.id} value={v.id}>{v.visit_number} ({v.id.slice(0, 8)})</option>)}
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Discount</label>
            <input value={discount} onChange={(e) => setDiscount(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
          </div>
          <Button type="submit" icon={<Plus className="w-3.5 h-3.5" />}>Create Visit Invoice</Button>
        </form>

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px]">
            <FileSpreadsheet className="w-4 h-4 text-[#6d4aff]" />
            <span>Invoices ({invoices.length})</span>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading invoices...</div>
          ) : invoices.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No invoices found.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Invoice #</th>
                    <th className="py-2.5 px-4">Total</th>
                    <th className="py-2.5 px-4">Paid</th>
                    <th className="py-2.5 px-4">Outstanding</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {invoices.map((inv) => (
                    <tr key={inv.id}>
                      <td className="py-2.5 px-4 font-mono font-semibold">{inv.invoice_number}</td>
                      <td className="py-2.5 px-4">{inv.total}</td>
                      <td className="py-2.5 px-4 text-[#159b72]">{inv.amount_paid}</td>
                      <td className="py-2.5 px-4 font-semibold">{inv.outstanding_balance}</td>
                      <td className="py-2.5 px-4"><Badge variant={inv.status === 'paid' ? 'active' : 'neutral'}>{inv.status}</Badge></td>
                      <td className="py-2.5 px-4 text-right space-x-2">
                        {inv.status === 'draft' && (
                          <>
                            <Button size="sm" variant="outline" onClick={() => setActiveInvoiceId(inv.id)}>
                              Post Charge
                            </Button>
                            <Button size="sm" variant="secondary" onClick={() => void handleIssueInvoice(inv.id)}>
                              Issue
                            </Button>
                          </>
                        )}
                        {inv.status !== 'paid' && inv.status !== 'voided' && (
                          <Button
                            size="sm"
                            variant="primary"
                            icon={<CreditCard className="w-3 h-3" />}
                            onClick={() => {
                              setPaymentInvoice(inv);
                              setPayAmount(inv.outstanding_balance);
                            }}
                          >
                            Record Payment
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

        {activeInvoiceId && (
          <form onSubmit={handlePostCharge} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">Post Charge to Invoice {activeInvoiceId}</h3>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
              <select value={chargeType} onChange={(e) => setChargeType(e.target.value as 'consultation' | 'diagnostic' | 'pharmacy')} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="consultation">Consultation</option>
                <option value="diagnostic">Diagnostic Order</option>
                <option value="pharmacy">Pharmacy Sale</option>
              </select>
              <select required value={departmentId} onChange={(e) => setDepartmentId(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">Select Department...</option>
                {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
              <input required value={sourceRecordId} onChange={(e) => setSourceRecordId(e.target.value)} placeholder="Consultation / TestOrder / Sale UUID" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <div className="flex gap-2">
                <Button type="submit" size="sm">Post Charge</Button>
                <Button size="sm" variant="outline" onClick={() => setActiveInvoiceId(null)}>Cancel</Button>
              </div>
            </div>
          </form>
        )}

        {paymentInvoice && (
          <form onSubmit={handleRecordPayment} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">
              Record Payment for {paymentInvoice.invoice_number} (Outstanding: {paymentInvoice.outstanding_balance})
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
              <select required value={accountId} onChange={(e) => setAccountId(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">Select Account...</option>
                {accounts.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.account_type})</option>)}
              </select>
              <input required value={payAmount} onChange={(e) => setPayAmount(e.target.value)} placeholder="Amount" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <select value={payMethod} onChange={(e) => setPayMethod(e.target.value as 'cash' | 'card' | 'bank_transfer' | 'mobile_wallet')} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="cash">Cash</option>
                <option value="card">Card</option>
                <option value="bank_transfer">Bank Transfer</option>
                <option value="mobile_wallet">Mobile Wallet</option>
              </select>
              <input value={referenceNo} onChange={(e) => setReferenceNo(e.target.value)} placeholder="Reference # (optional)" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm">Submit Payment</Button>
              <Button size="sm" variant="outline" onClick={() => setPaymentInvoice(null)}>Cancel</Button>
            </div>
          </form>
        )}
      </div>
    </DashboardLayout>
  );
};
