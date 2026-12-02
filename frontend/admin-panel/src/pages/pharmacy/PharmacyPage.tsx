import React, { useCallback, useEffect, useState } from 'react';
import { PackageCheck, Pill, RefreshCw } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { ApiClientError, apiFetch, unwrapList } from '../../services/apiClient';

type DispensingStatus = 'pending' | 'partially_dispensed' | 'fully_dispensed' | 'no_items';
type QueueStatusFilter = '' | DispensingStatus;
type QueueDateMode = 'order' | 'prescription' | 'consultation';

interface PharmacyPrescriptionItemProgress {
  prescription_item_id: string;
  medicine_id: string | null;
  prescribed_quantity: number;
  dispensed_quantity: number;
  remaining_quantity: number;
  is_fully_dispensed: boolean;
}

interface MedicineBatch {
  id: string;
  medicine: string;
  medicine_name: string | null;
  batch_number: string;
  expiry_date: string;
  quantity_available: number;
  selling_price: string;
}

interface PharmacyPrescription {
  id: string;
  patient_name: string | null;
  doctor_name: string | null;
  prescribed_at: string;
  is_completed: boolean;
  dispensing_summary: {
    status: DispensingStatus;
    items_count: number;
    items: PharmacyPrescriptionItemProgress[];
  };
  items: Array<{
    id: string;
    medicine_id: string | null;
    medicine_name: string | null;
    medicine_generic_name: string | null;
    manual_medicine_name: string | null;
    manual_medicine_details: string | null;
    dosage: string | null;
    frequency: string | null;
    duration_days: number;
    quantity: number;
    instructions: string | null;
  }>;
}

interface MedicineSale {
  id: string;
  sale_number: string;
  patient_name: string | null;
  total_amount: string;
  status: string;
  sale_date: string;
}

function describeApiError(error: unknown, fallback: string): string {
  if (error instanceof ApiClientError && error.fieldErrors) {
    const details = Object.entries(error.fieldErrors)
      .map(([field, message]) => `${field}: ${message}`)
      .join(' · ');
    if (details) return details;
  }
  return error instanceof Error ? error.message : fallback;
}

export const PharmacyPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId } = useAuth();
  const [prescriptions, setPrescriptions] = useState<PharmacyPrescription[]>([]);
  const [batches, setBatches] = useState<MedicineBatch[]>([]);
  const [sales, setSales] = useState<MedicineSale[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [selectedBatches, setSelectedBatches] = useState<Record<string, string>>({});
  const [dispenseQty, setDispenseQty] = useState<Record<string, number>>({});
  const [queueStatus, setQueueStatus] = useState<QueueStatusFilter>('');
  const [dateMode, setDateMode] = useState<QueueDateMode>('order');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [completedOnly, setCompletedOnly] = useState(false);
  const [appliedFilters, setAppliedFilters] = useState({
    status: '' as QueueStatusFilter,
    dateMode: 'order' as QueueDateMode,
    dateFrom: '',
    dateTo: '',
    completedOnly: false,
  });

  const loadData = useCallback(async () => {
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const queueParams = new URLSearchParams({
        completed_only: String(appliedFilters.completedOnly),
      });
      if (appliedFilters.status) queueParams.set('dispensing_status', appliedFilters.status);
      if (appliedFilters.dateFrom) {
        const fromKey = appliedFilters.dateMode === 'consultation'
          ? 'consultation_date_from'
          : appliedFilters.dateMode === 'prescription'
            ? 'prescription_date_from'
            : 'date_from';
        queueParams.set(fromKey, appliedFilters.dateFrom);
      }
      if (appliedFilters.dateTo) {
        const toKey = appliedFilters.dateMode === 'consultation'
          ? 'consultation_date_to'
          : appliedFilters.dateMode === 'prescription'
            ? 'prescription_date_to'
            : 'date_to';
        queueParams.set(toKey, appliedFilters.dateTo);
      }
      const [pRes, bRes, sRes] = await Promise.all([
        apiFetch<PharmacyPrescription[] | { results: PharmacyPrescription[] }>(
          `/api/pharmacy/prescriptions/?${queueParams.toString()}`,
          { method: 'GET' },
          { hospitalId: activeHospitalId }
        ),
        apiFetch<MedicineBatch[] | { results: MedicineBatch[] }>(
          '/api/pharmacy/batches/',
          { method: 'GET' },
          { hospitalId: activeHospitalId }
        ),
        apiFetch<MedicineSale[] | { results: MedicineSale[] }>(
          '/api/pharmacy/sales/',
          { method: 'GET' },
          { hospitalId: activeHospitalId }
        ),
      ]);
      setPrescriptions(unwrapList(pRes));
      setBatches(unwrapList(bRes));
      setSales(unwrapList(sRes));
    } catch (err) {
      setError(describeApiError(err, 'Failed to load pharmacy data.'));
    } finally {
      setLoading(false);
    }
  }, [activeHospitalId, appliedFilters]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const applyQueueFilters = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (dateFrom && dateTo && dateFrom > dateTo) {
      setError('The end date must be on or after the start date.');
      return;
    }
    setAppliedFilters({ status: queueStatus, dateMode, dateFrom, dateTo, completedOnly });
  };

  const clearQueueFilters = () => {
    setQueueStatus('');
    setDateMode('order');
    setDateFrom('');
    setDateTo('');
    setCompletedOnly(false);
    setAppliedFilters({
      status: '',
      dateMode: 'order',
      dateFrom: '',
      dateTo: '',
      completedOnly: false,
    });
  };

  const getItemProgress = (prescription: PharmacyPrescription, item: PharmacyPrescription['items'][number]) =>
    prescription.dispensing_summary?.items?.find(
      (progress) => progress.prescription_item_id === item.id
    ) ?? {
      prescription_item_id: item.id,
      medicine_id: item.medicine_id,
      prescribed_quantity: item.quantity,
      dispensed_quantity: 0,
      remaining_quantity: item.quantity,
      is_fully_dispensed: false,
    };

  const getAvailableBatches = (item: PharmacyPrescription['items'][number]) =>
    item.medicine_id
      ? batches.filter((batch) => batch.medicine === item.medicine_id && batch.quantity_available > 0)
      : [];

  const handleDispense = async (prescription: PharmacyPrescription) => {
    if (!activeHospitalId) return;
    setError(null);
    setSuccess(null);

    const payloadItems = (prescription.items ?? [])
      .map((item) => {
        const progress = getItemProgress(prescription, item);
        if (!item.medicine_id || progress.remaining_quantity <= 0) return null;
        const availableBatches = getAvailableBatches(item);
        const selectedBatch = availableBatches.find((batch) => batch.id === selectedBatches[item.id]);
        const batch = selectedBatch ?? availableBatches[0];
        if (!batch) return null;
        const requested = dispenseQty[item.id] ?? progress.remaining_quantity;
        const qty = Math.min(Math.max(1, requested), progress.remaining_quantity, batch.quantity_available);
        return {
          prescription_item_id: item.id,
          batch_id: batch.id,
          quantity: qty,
        };
      })
      .filter((x): x is { prescription_item_id: string; batch_id: string; quantity: number } => x !== null);

    if (payloadItems.length === 0) {
      setError('No catalog medicine has both remaining prescribed quantity and an available matching batch. Manual medicines require manual review.');
      return;
    }

    try {
      const res = await apiFetch<{ sale_number: string }>(
        '/api/pharmacy/prescriptions/dispense/',
        {
          method: 'POST',
          body: JSON.stringify({
            prescription_id: prescription.id,
            items: payloadItems,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Dispensed successfully. MedicineSale ${res.sale_number} recorded.`);
      await loadData();
    } catch (err) {
      setError(describeApiError(err, 'Failed to dispense prescription.'));
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Pharmacy & Dispensing"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Pharmacy Dispensing &amp; Inventory</h2>
            <p className="text-[11px] text-[#77778b]">
              Dispense prescriptions from active medicine batches, update stock, and record sales.
            </p>
          </div>
          <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadData()}>
            Refresh
          </Button>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        <form onSubmit={applyQueueFilters} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-[11px] font-semibold text-[#55556b]">
            Dispensing status
            <select
              value={queueStatus}
              onChange={(event) => setQueueStatus(event.target.value as QueueStatusFilter)}
              className="h-[36px] min-w-[170px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px] font-normal"
            >
              <option value="">All statuses</option>
              <option value="pending">Pending</option>
              <option value="partially_dispensed">Partially dispensed</option>
              <option value="fully_dispensed">Fully dispensed</option>
              <option value="no_items">No items</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[11px] font-semibold text-[#55556b]">
            Date applies to
            <select
              value={dateMode}
              onChange={(event) => setDateMode(event.target.value as QueueDateMode)}
              className="h-[36px] min-w-[160px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px] font-normal"
            >
              <option value="order">Prescription date</option>
              <option value="prescription">Prescription date (explicit)</option>
              <option value="consultation">Consultation date</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[11px] font-semibold text-[#55556b]">
            From
            <input
              type="date"
              value={dateFrom}
              onChange={(event) => setDateFrom(event.target.value)}
              className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px] font-normal"
            />
          </label>
          <label className="flex flex-col gap-1 text-[11px] font-semibold text-[#55556b]">
            To
            <input
              type="date"
              value={dateTo}
              onChange={(event) => setDateTo(event.target.value)}
              className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px] font-normal"
            />
          </label>
          <label className="flex h-[36px] items-center gap-2 text-[11px] text-[#55556b]">
            <input
              type="checkbox"
              checked={completedOnly}
              onChange={(event) => setCompletedOnly(event.target.checked)}
              className="accent-[#6d4aff]"
            />
            Completed consultations only
          </label>
          <Button type="submit" size="sm" disabled={loading}>Apply filters</Button>
          <Button type="button" variant="outline" size="sm" onClick={clearQueueFilters} disabled={loading}>Clear</Button>
        </form>

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px]">
            <Pill className="w-4 h-4 text-[#6d4aff]" />
            <span>Prescriptions ({prescriptions.length})</span>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading prescriptions...</div>
          ) : prescriptions.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No prescriptions available.</div>
          ) : (
            <div className="divide-y divide-[#eae8f1]">
              {prescriptions.map((p) => {
                const dispensingStatus = p.dispensing_summary?.status || 'pending';
                const items = p.items ?? [];
                const hasDispensableCatalogItem = items.some((item) =>
                  Boolean(item.medicine_id)
                  && getItemProgress(p, item).remaining_quantity > 0
                  && getAvailableBatches(item).length > 0
                );
                const statusVariant = dispensingStatus === 'fully_dispensed'
                  ? 'active'
                  : dispensingStatus === 'partially_dispensed'
                    ? 'inactive'
                    : dispensingStatus === 'pending'
                      ? 'pending'
                      : 'neutral';
                return (
                  <div key={p.id} className="p-4 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="text-[12px]">
                        <span className="font-bold text-[#202033]">{p.patient_name || 'Patient'}</span>
                        {p.doctor_name && <span className="text-[#77778b] ml-2">Dr. {p.doctor_name}</span>}
                        <span className="text-[#77778b] ml-2">{new Date(p.prescribed_at).toLocaleDateString()}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant={statusVariant}>{dispensingStatus.replace(/_/g, ' ')}</Badge>
                        {hasDispensableCatalogItem && (
                          <Button size="sm" variant="primary" icon={<PackageCheck className="w-3 h-3" />} onClick={() => void handleDispense(p)}>
                            Dispense catalog items
                          </Button>
                        )}
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      {items.length === 0 && (
                        <p className="rounded-[8px] bg-[#f8f7fb] px-3 py-2 text-[11px] text-[#77778b]">This prescription has no medicine items.</p>
                      )}
                      {items.map((item) => {
                        const progress = getItemProgress(p, item);
                        const remaining = progress.remaining_quantity;
                        const isManual = !item.medicine_id;
                        const itemStatus = remaining === 0
                          ? 'fully dispensed'
                          : progress.dispensed_quantity > 0
                            ? 'partially dispensed'
                            : 'pending';
                        const itemStatusVariant = remaining === 0
                          ? 'active'
                          : progress.dispensed_quantity > 0
                            ? 'inactive'
                            : 'pending';
                        const medBatches = getAvailableBatches(item);
                        const selectedBatch = medBatches.find((batch) => batch.id === selectedBatches[item.id]) ?? medBatches[0];
                        const maxQuantity = Math.min(remaining, selectedBatch?.quantity_available ?? remaining);
                        const medicineName = item.manual_medicine_name || item.medicine_name || 'Unnamed medicine';
                        return (
                          <div key={item.id} className={`flex flex-wrap items-center justify-between gap-3 rounded-[8px] px-3 py-3 text-[12px] ${isManual ? 'bg-[#fff9ed] border border-[#fde6b8]' : 'bg-[#f8f7fb]'}`}>
                            <div className="min-w-[220px] flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-semibold">{medicineName}</span>
                                <Badge variant={isManual ? 'inactive' : 'neutral'}>{isManual ? 'Manual entry' : 'Catalog medicine'}</Badge>
                                <Badge variant={itemStatusVariant}>{itemStatus}</Badge>
                              </div>
                              {item.medicine_generic_name && <p className="mt-1 text-[11px] text-[#77778b]">{item.medicine_generic_name}</p>}
                              <p className="mt-1 text-[11px] text-[#77778b]">
                                {item.dosage || 'Dosage not provided'} · {item.frequency || 'Frequency not provided'} · {item.duration_days} days
                              </p>
                              <p className="mt-1 text-[11px] font-medium text-[#55556b]">
                                Prescribed: {progress.prescribed_quantity} · Dispensed: {progress.dispensed_quantity} · Remaining: {remaining}
                              </p>
                              {item.instructions && <p className="mt-1 text-[11px] text-[#77778b]">Instructions: {item.instructions}</p>}
                              {isManual && item.manual_medicine_details && (
                                <p className="mt-2 text-[11px] text-[#55556b]">Details: {item.manual_medicine_details}</p>
                              )}
                              {isManual && <p className="mt-2 text-[11px] font-semibold text-[#9a6700]">Manual review required. Inventory dispensing is unavailable for manual medicines.</p>}
                            </div>
                            {!isManual && remaining > 0 && (
                              <div className="flex items-center gap-2">
                                <select
                                  value={selectedBatch?.id ?? ''}
                                  onChange={(e) => setSelectedBatches((prev) => ({ ...prev, [item.id]: e.target.value }))}
                                  className="h-[32px] px-2 rounded-[6px] border border-[#dad7e8] bg-white text-[11px]"
                                >
                                  {medBatches.length === 0 ? (
                                    <option value="">No stock batch</option>
                                  ) : (
                                    medBatches.map((b) => (
                                      <option key={b.id} value={b.id}>
                                        {b.batch_number} (Avail: {b.quantity_available}, Price: {b.selling_price})
                                      </option>
                                    ))
                                  )}
                                </select>
                                <input
                                  type="number"
                                  min={1}
                                  max={maxQuantity}
                                  disabled={!selectedBatch}
                                  value={Math.min(dispenseQty[item.id] ?? maxQuantity, maxQuantity)}
                                  onChange={(e) => setDispenseQty((prev) => ({ ...prev, [item.id]: Number(e.target.value) }))}
                                  className="w-16 h-[32px] px-2 rounded-[6px] border border-[#dad7e8] text-[11px]"
                                />
                              </div>
                            )}
                            {!isManual && remaining > 0 && medBatches.length === 0 && (
                              <span className="text-[11px] text-[#9a6700]">No matching stock batch available.</span>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] font-bold text-[13px] text-[#202033]">
            Recent Medicine Sales ({sales.length})
          </div>
          {sales.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No medicine sales recorded yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Sale #</th>
                    <th className="py-2.5 px-4">Patient</th>
                    <th className="py-2.5 px-4">Total</th>
                    <th className="py-2.5 px-4">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {sales.map((s) => (
                    <tr key={s.id}>
                      <td className="py-2.5 px-4 font-mono font-semibold">{s.sale_number}</td>
                      <td className="py-2.5 px-4">{s.patient_name || 'Walk-in'}</td>
                      <td className="py-2.5 px-4 font-semibold">{s.total_amount}</td>
                      <td className="py-2.5 px-4"><Badge variant="active">{s.status}</Badge></td>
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
