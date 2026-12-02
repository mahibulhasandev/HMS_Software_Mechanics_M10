import React, { useCallback, useEffect, useState } from 'react';
import { PackageCheck, Pill, RefreshCw } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';

interface MedicineBatch {
  id: string;
  medicine: string;
  medicine_name: string;
  batch_number: string;
  expiry_date: string;
  quantity_available: number;
  selling_price: string;
}

interface PrescriptionItemSummary {
  prescription_item_id: string;
  medicine_id: string | null;
  prescribed_quantity: number;
  dispensed_quantity: number;
  remaining_quantity: number;
  is_fully_dispensed: boolean;
}

interface PharmacyPrescription {
  id: string;
  patient_name: string;
  doctor_name: string;
  prescribed_at: string;
  is_completed: boolean;
  dispensing_summary: {
    status: string;
    items: PrescriptionItemSummary[];
  };
  items: Array<{
    id: string;
    medicine_id: string;
    medicine_name: string;
    dosage: string;
    frequency: string;
    quantity: number;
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

  const loadData = useCallback(async () => {
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [pRes, bRes, sRes] = await Promise.all([
        apiFetch<PharmacyPrescription[] | { results: PharmacyPrescription[] }>(
          '/api/pharmacy/prescriptions/?completed_only=false',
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
      setError(err instanceof Error ? err.message : 'Failed to load pharmacy data.');
    } finally {
      setLoading(false);
    }
  }, [activeHospitalId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleDispense = async (prescription: PharmacyPrescription) => {
    if (!activeHospitalId) return;
    setError(null);
    setSuccess(null);

    const payloadItems = prescription.items
      .map((item) => {
        const summary = prescription.dispensing_summary?.items?.find(
          (s) => s.prescription_item_id === item.id
        );
        const remaining = summary ? summary.remaining_quantity : item.quantity;
        if (remaining <= 0) return null;
        const matchingBatch =
          selectedBatches[item.id] ||
          batches.find((b) => b.medicine === item.medicine_id && b.quantity_available > 0)?.id;
        if (!matchingBatch) return null;
        const qty = dispenseQty[item.id] ?? remaining;
        return {
          prescription_item_id: item.id,
          batch_id: matchingBatch,
          quantity: qty,
        };
      })
      .filter((x): x is { prescription_item_id: string; batch_id: string; quantity: number } => x !== null);

    if (payloadItems.length === 0) {
      setError('No available batch or remaining quantity to dispense for this prescription.');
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
      setError(err instanceof Error ? err.message : 'Failed to dispense prescription.');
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
                const status = p.dispensing_summary?.status || 'pending';
                return (
                  <div key={p.id} className="p-4 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="text-[12px]">
                        <span className="font-bold text-[#202033]">{p.patient_name || 'Patient'}</span>
                        <span className="text-[#77778b] ml-2">Dr. {p.doctor_name}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant={status === 'fully_dispensed' ? 'active' : 'neutral'}>{status}</Badge>
                        {status !== 'fully_dispensed' && (
                          <Button size="sm" variant="primary" icon={<PackageCheck className="w-3 h-3" />} onClick={() => void handleDispense(p)}>
                            Dispense
                          </Button>
                        )}
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      {p.items.map((item) => {
                        const medBatches = batches.filter((b) => b.medicine === item.medicine_id && b.quantity_available > 0);
                        const summary = p.dispensing_summary?.items?.find((s) => s.prescription_item_id === item.id);
                        const remaining = summary ? summary.remaining_quantity : item.quantity;
                        return (
                          <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 bg-[#f8f7fb] rounded-[8px] px-3 py-2 text-[12px]">
                            <div>
                              <span className="font-semibold">{item.medicine_name || 'Medicine'}</span>{' '}
                              <span className="text-[#77778b]">({item.dosage}, {item.frequency}) · Remaining: {remaining}</span>
                            </div>
                            {remaining > 0 && (
                              <div className="flex items-center gap-2">
                                <select
                                  value={selectedBatches[item.id] ?? (medBatches[0]?.id || '')}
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
                                  max={remaining}
                                  value={dispenseQty[item.id] ?? remaining}
                                  onChange={(e) => setDispenseQty((prev) => ({ ...prev, [item.id]: Number(e.target.value) }))}
                                  className="w-16 h-[32px] px-2 rounded-[6px] border border-[#dad7e8] text-[11px]"
                                />
                              </div>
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
