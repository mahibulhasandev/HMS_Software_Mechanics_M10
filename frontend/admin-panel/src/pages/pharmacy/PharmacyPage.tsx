import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { PackageCheck, PackagePlus, Pencil, Pill, Plus, RefreshCw, Search } from 'lucide-react';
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
  manufacturing_date: string | null;
  expiry_date: string;
  quantity_received: number;
  quantity_available: number;
  purchase_price: string;
  selling_price: string;
}

interface MedicineCatalogItem {
  id: string;
  medicine_code: string;
  name: string;
  generic_name: string;
  category_name: string | null;
  medicine_type: string;
  strength: string;
  unit: string;
  purchase_price: string;
  selling_price: string;
  reorder_level: number;
  is_active: boolean;
  total_stock: number;
}

interface StockTransactionItem {
  id: string;
  batch_number: string;
  medicine_name: string;
  transaction_type: string;
  quantity_change: number;
  reference_number: string;
  notes: string;
  created_at: string;
}

interface MedicineCategoryOption {
  id: string;
  name: string;
  is_active: boolean;
}

interface SupplierOption {
  id: string;
  name: string;
  phone: string;
  is_active: boolean;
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
  const [medicines, setMedicines] = useState<MedicineCatalogItem[]>([]);
  const [categories, setCategories] = useState<MedicineCategoryOption[]>([]);
  const [suppliers, setSuppliers] = useState<SupplierOption[]>([]);
  const [stockTransactions, setStockTransactions] = useState<StockTransactionItem[]>([]);
  const [sales, setSales] = useState<MedicineSale[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Medicine Creation state
  const [newMedCategory, setNewMedCategory] = useState('');
  const [newMedCode, setNewMedCode] = useState('');
  const [newMedName, setNewMedName] = useState('');
  const [newMedGeneric, setNewMedGeneric] = useState('');
  const [newMedType, setNewMedType] = useState('tablet');
  const [newMedStrength, setNewMedStrength] = useState('');
  const [newMedUnit, setNewMedUnit] = useState('Piece');
  const [newMedPurchasePrice, setNewMedPurchasePrice] = useState('0.00');
  const [newMedSellingPrice, setNewMedSellingPrice] = useState('0.00');
  const [newMedReorderLevel, setNewMedReorderLevel] = useState(10);
  const [newMedDescription, setNewMedDescription] = useState('');
  const [newMedActive, setNewMedActive] = useState(true);
  const [submittingMedicine, setSubmittingMedicine] = useState(false);

  // Quick Category / Supplier creation
  const [newCategoryName, setNewCategoryName] = useState('');
  const [newSupplierName, setNewSupplierName] = useState('');
  const [newSupplierPhone, setNewSupplierPhone] = useState('');
  const [dispensingId, setDispensingId] = useState<string | null>(null);
  const [savingMedicine, setSavingMedicine] = useState(false);
  const [creatingCategory, setCreatingCategory] = useState(false);
  const [creatingSupplier, setCreatingSupplier] = useState(false);

  // Batch Stock Intake state
  const [batchMedicineId, setBatchMedicineId] = useState('');
  const [batchSupplierId, setBatchSupplierId] = useState('');
  const [batchNumber, setBatchNumber] = useState('');
  const [batchMfgDate, setBatchMfgDate] = useState('');
  const [batchExpiryDate, setBatchExpiryDate] = useState('');
  const [batchQtyReceived, setBatchQtyReceived] = useState(1);
  const [batchPurchasePrice, setBatchPurchasePrice] = useState('0.00');
  const [batchSellingPrice, setBatchSellingPrice] = useState('0.00');
  const [submittingBatch, setSubmittingBatch] = useState(false);

  const [medSearch, setMedSearch] = useState('');
  const [medFilter, setMedFilter] = useState<'all' | 'active' | 'low_stock'>('all');
  const [editingMed, setEditingMed] = useState<MedicineCatalogItem | null>(null);
  const [editSellPrice, setEditSellPrice] = useState('');
  const [editReorderLevel, setEditReorderLevel] = useState(10);
  const [editMedActive, setEditMedActive] = useState(true);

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

  const loadSeqRef = useRef(0);
  const activeHospitalIdRef = useRef(activeHospitalId);

  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
  }, [activeHospitalId]);

  useEffect(() => {
    loadSeqRef.current += 1;
    setPrescriptions([]);
    setBatches([]);
    setSales([]);
    setMedicines([]);
    setCategories([]);
    setSuppliers([]);
    setStockTransactions([]);
    setNewMedCategory('');
    setNewMedCode('');
    setNewMedName('');
    setNewMedGeneric('');
    setNewMedType('tablet');
    setNewMedStrength('');
    setNewMedUnit('Piece');
    setNewMedPurchasePrice('0.00');
    setNewMedSellingPrice('0.00');
    setNewMedReorderLevel(10);
    setNewMedDescription('');
    setNewMedActive(true);
    setNewCategoryName('');
    setNewSupplierName('');
    setNewSupplierPhone('');
    setBatchMedicineId('');
    setBatchSupplierId('');
    setBatchNumber('');
    setBatchMfgDate('');
    setBatchExpiryDate('');
    setBatchQtyReceived(1);
    setBatchPurchasePrice('0.00');
    setBatchSellingPrice('0.00');
    setMedSearch('');
    setMedFilter('all');
    setEditingMed(null);
    setSelectedBatches({});
    setDispenseQty({});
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
    setError(null);
    setSuccess(null);
  }, [activeHospitalId]);

  const loadData = useCallback(async () => {
    const seq = ++loadSeqRef.current;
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
      const [pRes, bRes, sRes, mRes, txRes, catRes, supRes] = await Promise.all([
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
        apiFetch<MedicineCatalogItem[] | { results: MedicineCatalogItem[] }>(
          '/api/pharmacy/medicines/',
          { method: 'GET' },
          { hospitalId: activeHospitalId }
        ),
        apiFetch<StockTransactionItem[] | { results: StockTransactionItem[] }>(
          '/api/pharmacy/stock-transactions/',
          { method: 'GET' },
          { hospitalId: activeHospitalId }
        ),
        apiFetch<MedicineCategoryOption[] | { results: MedicineCategoryOption[] }>(
          '/api/pharmacy/categories/',
          { method: 'GET' },
          { hospitalId: activeHospitalId }
        ),
        apiFetch<SupplierOption[] | { results: SupplierOption[] }>(
          '/api/pharmacy/suppliers/',
          { method: 'GET' },
          { hospitalId: activeHospitalId }
        ),
      ]);
      if (seq !== loadSeqRef.current) return;
      setPrescriptions(unwrapList(pRes));
      setBatches(unwrapList(bRes));
      setSales(unwrapList(sRes));
      const medList = unwrapList(mRes);
      const catList = unwrapList(catRes).filter((c) => c.is_active);
      const supList = unwrapList(supRes).filter((s) => s.is_active);
      setMedicines(medList);
      setCategories(catList);
      setSuppliers(supList);
      setStockTransactions(unwrapList(txRes));
      setNewMedCategory((prev) =>
        prev && catList.some((c) => c.id === prev) ? prev : (catList[0]?.id ?? '')
      );
      setBatchMedicineId((prev) =>
        prev && medList.some((m) => m.id === prev) ? prev : (medList[0]?.id ?? '')
      );
      setBatchSupplierId((prev) =>
        prev && supList.some((s) => s.id === prev) ? prev : ''
      );
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setError(describeApiError(err, 'Failed to load pharmacy data.'));
    } finally {
      if (seq === loadSeqRef.current) setLoading(false);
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

  const getAvailableBatches = (item: PharmacyPrescription['items'][number]) => {
    const today = new Date().toISOString().slice(0, 10);
    return item.medicine_id
      ? batches.filter(
          (batch) =>
            batch.medicine === item.medicine_id &&
            batch.quantity_available > 0 &&
            batch.expiry_date >= today
        )
      : [];
  };

  const handleDispense = async (prescription: PharmacyPrescription) => {
    if (!activeHospitalId || dispensingId) return;
    setDispensingId(prescription.id);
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
      setDispensingId(null);
      setError('No catalog medicine has both remaining prescribed quantity and an available non-expired matching batch. Manual medicines require manual review.');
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
    } finally {
      setDispensingId(null);
    }
  };

  const filteredMedicines = useMemo(() => {
    const q = medSearch.trim().toLowerCase();
    return medicines.filter((m) => {
      if (medFilter === 'active' && !m.is_active) return false;
      if (medFilter === 'low_stock' && m.total_stock > m.reorder_level) return false;
      if (!q) return true;
      return (
        m.name.toLowerCase().includes(q) ||
        m.medicine_code.toLowerCase().includes(q) ||
        (m.generic_name || '').toLowerCase().includes(q)
      );
    });
  }, [medicines, medSearch, medFilter]);

  const handleSaveMedicine = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !editingMed || savingMedicine) return;
    setSavingMedicine(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/pharmacy/medicines/${editingMed.id}/`,
        {
          method: 'PATCH',
          body: JSON.stringify({
            selling_price: editSellPrice,
            reorder_level: Number(editReorderLevel),
            is_active: editMedActive,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Updated medicine ${editingMed.name}.`);
      setEditingMed(null);
      await loadData();
    } catch (err) {
      setError(describeApiError(err, 'Failed to update medicine.'));
    } finally {
      setSavingMedicine(false);
    }
  };

  const getBatchExpiryBadge = (expiryDate: string) => {
    const today = new Date();
    const exp = new Date(expiryDate);
    const diffDays = Math.ceil((exp.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));
    if (diffDays < 0) return <Badge variant="suspended">Expired</Badge>;
    if (diffDays <= 30) return <Badge variant="pending">Expiring ({diffDays}d)</Badge>;
    return <Badge variant="active">Valid</Badge>;
  };

  const handleQuickCreateCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    const requestHospitalId = activeHospitalId;
    if (!requestHospitalId || !newCategoryName.trim() || creatingCategory) return;
    setCreatingCategory(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await apiFetch<MedicineCategoryOption>(
        '/api/pharmacy/categories/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: requestHospitalId,
            name: newCategoryName.trim(),
            is_active: true,
          }),
        },
        { hospitalId: requestHospitalId }
      );
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setNewCategoryName('');
      setSuccess(`Category '${created.name}' added.`);
      await loadData();
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setNewMedCategory(created.id);
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setError(describeApiError(err, 'Failed to create medicine category.'));
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId) setCreatingCategory(false);
    }
  };

  const handleQuickCreateSupplier = async (e: React.FormEvent) => {
    e.preventDefault();
    const requestHospitalId = activeHospitalId;
    if (!requestHospitalId || !newSupplierName.trim() || !newSupplierPhone.trim() || creatingSupplier) return;
    setCreatingSupplier(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await apiFetch<SupplierOption>(
        '/api/pharmacy/suppliers/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: requestHospitalId,
            name: newSupplierName.trim(),
            phone: newSupplierPhone.trim(),
            is_active: true,
          }),
        },
        { hospitalId: requestHospitalId }
      );
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setNewSupplierName('');
      setNewSupplierPhone('');
      setSuccess(`Supplier '${created.name}' added.`);
      await loadData();
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setBatchSupplierId(created.id);
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setError(describeApiError(err, 'Failed to create supplier.'));
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId) setCreatingSupplier(false);
    }
  };

  const handleCreateMedicine = async (e: React.FormEvent) => {
    e.preventDefault();
    const requestHospitalId = activeHospitalId;
    if (!requestHospitalId || submittingMedicine) return;
    if (!newMedCategory || !newMedCode.trim() || !newMedName.trim()) {
      setError('Category, medicine code, and medicine name are required.');
      return;
    }
    const pPrice = Number(newMedPurchasePrice);
    const sPrice = Number(newMedSellingPrice);
    if (Number.isNaN(pPrice) || pPrice < 0 || Number.isNaN(sPrice) || sPrice < 0 || newMedReorderLevel < 0) {
      setError('Prices and reorder level must be valid non-negative numbers.');
      return;
    }
    setSubmittingMedicine(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await apiFetch<MedicineCatalogItem>(
        '/api/pharmacy/medicines/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: requestHospitalId,
            category: newMedCategory,
            medicine_code: newMedCode.trim(),
            name: newMedName.trim(),
            generic_name: newMedGeneric.trim(),
            medicine_type: newMedType,
            strength: newMedStrength.trim(),
            unit: newMedUnit.trim() || 'Piece',
            purchase_price: pPrice.toFixed(2),
            selling_price: sPrice.toFixed(2),
            reorder_level: Number(newMedReorderLevel),
            description: newMedDescription.trim(),
            is_active: newMedActive,
          }),
        },
        { hospitalId: requestHospitalId }
      );
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setSuccess(`Medicine '${created.name}' (${created.medicine_code}) created.`);
      setNewMedCode('');
      setNewMedName('');
      setNewMedGeneric('');
      setNewMedStrength('');
      setNewMedDescription('');
      await loadData();
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setBatchMedicineId(created.id);
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setError(describeApiError(err, 'Failed to create medicine.'));
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId) setSubmittingMedicine(false);
    }
  };

  const handleReceiveBatch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingBatch) return;
    if (!batchMedicineId || !batchNumber.trim() || !batchExpiryDate) {
      setError('Medicine, batch number, and expiry date are required.');
      return;
    }
    const qty = Number(batchQtyReceived);
    const pPrice = Number(batchPurchasePrice);
    const sPrice = Number(batchSellingPrice);
    if (!Number.isInteger(qty) || qty <= 0) {
      setError('Received quantity must be a positive whole number.');
      return;
    }
    if (Number.isNaN(pPrice) || pPrice < 0 || Number.isNaN(sPrice) || sPrice < 0) {
      setError('Purchase and selling prices must be non-negative numbers.');
      return;
    }
    if (batchMfgDate && batchExpiryDate < batchMfgDate) {
      setError('Expiry date cannot be earlier than manufacturing date.');
      return;
    }
    setSubmittingBatch(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await apiFetch<MedicineBatch>(
        '/api/pharmacy/batches/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: activeHospitalId,
            medicine: batchMedicineId,
            supplier: batchSupplierId || null,
            batch_number: batchNumber.trim(),
            manufacturing_date: batchMfgDate || null,
            expiry_date: batchExpiryDate,
            quantity_received: qty,
            quantity_available: qty,
            purchase_price: pPrice.toFixed(2),
            selling_price: sPrice.toFixed(2),
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Received ${qty} units in Batch '${created.batch_number}' and recorded purchase ledger entry.`);
      setBatchNumber('');
      setBatchMfgDate('');
      setBatchExpiryDate('');
      setBatchQtyReceived(1);
      await loadData();
    } catch (err) {
      setError(describeApiError(err, 'Failed to receive medicine batch.'));
    } finally {
      setSubmittingBatch(false);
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
                        {p.doctor_name && <span className="text-[#77778b] ml-2">{p.doctor_name}</span>}
                        <span className="text-[#77778b] ml-2">{new Date(p.prescribed_at).toLocaleDateString()}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant={statusVariant}>{dispensingStatus.replace(/_/g, ' ')}</Badge>
                        {hasDispensableCatalogItem && (
                          <Button
                            size="sm"
                            variant="primary"
                            icon={<PackageCheck className="w-3 h-3" />}
                            disabled={dispensingId === p.id}
                            onClick={() => void handleDispense(p)}
                          >
                            {dispensingId === p.id ? 'Dispensing...' : 'Dispense catalog items'}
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

        {/* Medicine Creation Form */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#eae8f1] pb-2">
            <h3 className="text-[13px] font-bold text-[#202033] flex items-center gap-2">
              <Plus className="w-4 h-4 text-[#6d4aff]" />
              <span>Add Medicine to Catalog</span>
            </h3>
            <form onSubmit={handleQuickCreateCategory} className="flex items-center gap-1.5">
              <input
                value={newCategoryName}
                onChange={(e) => setNewCategoryName(e.target.value)}
                placeholder="New category name"
                aria-label="New category name"
                className="h-[30px] px-2.5 rounded-[7px] border border-[#dad7e8] text-[11px]"
              />
              <Button type="submit" size="sm" variant="outline" disabled={!activeHospitalId || !newCategoryName.trim()}>
                + Category
              </Button>
            </form>
          </div>

          <form onSubmit={handleCreateMedicine} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
            <div>
              <label htmlFor="med-category" className="block text-[10px] font-semibold text-[#77778b] mb-1">Category *</label>
              <select
                id="med-category"
                required
                value={newMedCategory}
                onChange={(e) => setNewMedCategory(e.target.value)}
                className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
              >
                <option value="">{categories.length === 0 ? 'Create a category first' : 'Select Category...'}</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="med-code" className="block text-[10px] font-semibold text-[#77778b] mb-1">Medicine Code *</label>
              <input id="med-code" required value={newMedCode} onChange={(e) => setNewMedCode(e.target.value)} placeholder="e.g. MED-001" className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div>
              <label htmlFor="med-name" className="block text-[10px] font-semibold text-[#77778b] mb-1">Medicine Name *</label>
              <input id="med-name" required value={newMedName} onChange={(e) => setNewMedName(e.target.value)} placeholder="e.g. Paracetamol" className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div>
              <label htmlFor="med-generic" className="block text-[10px] font-semibold text-[#77778b] mb-1">Generic Name</label>
              <input id="med-generic" value={newMedGeneric} onChange={(e) => setNewMedGeneric(e.target.value)} placeholder="e.g. Acetaminophen" className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>

            <div>
              <label htmlFor="med-type" className="block text-[10px] font-semibold text-[#77778b] mb-1">Type</label>
              <select id="med-type" value={newMedType} onChange={(e) => setNewMedType(e.target.value)} className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="tablet">Tablet</option>
                <option value="capsule">Capsule</option>
                <option value="syrup">Syrup</option>
                <option value="injection">Injection</option>
                <option value="cream">Cream</option>
                <option value="ointment">Ointment</option>
                <option value="drops">Drops</option>
                <option value="inhaler">Inhaler</option>
                <option value="other">Other</option>
              </select>
            </div>
            <div>
              <label htmlFor="med-strength" className="block text-[10px] font-semibold text-[#77778b] mb-1">Strength</label>
              <input id="med-strength" value={newMedStrength} onChange={(e) => setNewMedStrength(e.target.value)} placeholder="e.g. 500mg" className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div>
              <label htmlFor="med-unit" className="block text-[10px] font-semibold text-[#77778b] mb-1">Unit *</label>
              <input id="med-unit" required value={newMedUnit} onChange={(e) => setNewMedUnit(e.target.value)} placeholder="Piece / Bottle" className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div className="flex gap-2">
              <div className="w-1/2">
                <label htmlFor="med-buy" className="block text-[10px] font-semibold text-[#77778b] mb-1">Buy Price</label>
                <input id="med-buy" type="number" step="0.01" min={0} value={newMedPurchasePrice} onChange={(e) => setNewMedPurchasePrice(e.target.value)} className="w-full h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              </div>
              <div className="w-1/2">
                <label htmlFor="med-sell" className="block text-[10px] font-semibold text-[#77778b] mb-1">Sell Price</label>
                <input id="med-sell" type="number" step="0.01" min={0} value={newMedSellingPrice} onChange={(e) => setNewMedSellingPrice(e.target.value)} className="w-full h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              </div>
            </div>

            <div>
              <label htmlFor="med-reorder" className="block text-[10px] font-semibold text-[#77778b] mb-1">Reorder Level</label>
              <input id="med-reorder" type="number" min={0} value={newMedReorderLevel} onChange={(e) => setNewMedReorderLevel(Number(e.target.value))} className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="med-desc" className="block text-[10px] font-semibold text-[#77778b] mb-1">Description</label>
              <input id="med-desc" value={newMedDescription} onChange={(e) => setNewMedDescription(e.target.value)} placeholder="Optional clinical description" className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div className="flex items-center justify-between gap-2">
              <label className="flex items-center gap-1.5 text-[12px] text-[#202033]">
                <input type="checkbox" checked={newMedActive} onChange={(e) => setNewMedActive(e.target.checked)} />
                <span>Active</span>
              </label>
              <Button type="submit" disabled={submittingMedicine || !activeHospitalId || !newMedCategory}>
                {submittingMedicine ? 'Saving...' : 'Create Medicine'}
              </Button>
            </div>
          </form>
        </div>

        {/* Batch Stock Intake Form */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#eae8f1] pb-2">
            <h3 className="text-[13px] font-bold text-[#202033] flex items-center gap-2">
              <PackagePlus className="w-4 h-4 text-[#6d4aff]" />
              <span>Receive Batch Stock (Atomic Purchase Ledger)</span>
            </h3>
            <form onSubmit={handleQuickCreateSupplier} className="flex flex-wrap items-center gap-1.5">
              <input
                value={newSupplierName}
                onChange={(e) => setNewSupplierName(e.target.value)}
                placeholder="Supplier name"
                aria-label="Supplier name"
                className="h-[30px] px-2.5 rounded-[7px] border border-[#dad7e8] text-[11px]"
              />
              <input
                value={newSupplierPhone}
                onChange={(e) => setNewSupplierPhone(e.target.value)}
                placeholder="Supplier phone"
                aria-label="Supplier phone"
                className="h-[30px] px-2.5 rounded-[7px] border border-[#dad7e8] text-[11px]"
              />
              <Button type="submit" size="sm" variant="outline" disabled={!activeHospitalId || !newSupplierName.trim() || !newSupplierPhone.trim()}>
                + Supplier
              </Button>
            </form>
          </div>

          <form onSubmit={handleReceiveBatch} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
            <div>
              <label htmlFor="batch-med" className="block text-[10px] font-semibold text-[#77778b] mb-1">Medicine *</label>
              <select id="batch-med" required value={batchMedicineId} onChange={(e) => setBatchMedicineId(e.target.value)} className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">Select Medicine...</option>
                {medicines.map((m) => (
                  <option key={m.id} value={m.id}>{m.name} ({m.medicine_code})</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="batch-sup" className="block text-[10px] font-semibold text-[#77778b] mb-1">Supplier (Optional)</label>
              <select id="batch-sup" value={batchSupplierId} onChange={(e) => setBatchSupplierId(e.target.value)} className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">No Supplier / Direct</option>
                {suppliers.map((s) => (
                  <option key={s.id} value={s.id}>{s.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="batch-num" className="block text-[10px] font-semibold text-[#77778b] mb-1">Batch Number *</label>
              <input id="batch-num" required value={batchNumber} onChange={(e) => setBatchNumber(e.target.value)} placeholder="e.g. BATCH-2026-01" className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div>
              <label htmlFor="batch-qty" className="block text-[10px] font-semibold text-[#77778b] mb-1">Received Quantity *</label>
              <input id="batch-qty" type="number" min={1} required value={batchQtyReceived} onChange={(e) => setBatchQtyReceived(Number(e.target.value))} className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>

            <div>
              <label htmlFor="batch-mfg" className="block text-[10px] font-semibold text-[#77778b] mb-1">Manufacturing Date</label>
              <input id="batch-mfg" type="date" value={batchMfgDate} onChange={(e) => setBatchMfgDate(e.target.value)} className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div>
              <label htmlFor="batch-exp" className="block text-[10px] font-semibold text-[#77778b] mb-1">Expiry Date *</label>
              <input id="batch-exp" type="date" required value={batchExpiryDate} onChange={(e) => setBatchExpiryDate(e.target.value)} className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div className="flex gap-2">
              <div className="w-1/2">
                <label htmlFor="batch-buy" className="block text-[10px] font-semibold text-[#77778b] mb-1">Buy Price *</label>
                <input id="batch-buy" type="number" step="0.01" min={0} required value={batchPurchasePrice} onChange={(e) => setBatchPurchasePrice(e.target.value)} className="w-full h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              </div>
              <div className="w-1/2">
                <label htmlFor="batch-sell" className="block text-[10px] font-semibold text-[#77778b] mb-1">Sell Price *</label>
                <input id="batch-sell" type="number" step="0.01" min={0} required value={batchSellingPrice} onChange={(e) => setBatchSellingPrice(e.target.value)} className="w-full h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              </div>
            </div>
            <Button type="submit" disabled={submittingBatch || !activeHospitalId || !batchMedicineId}>
              {submittingBatch ? 'Receiving...' : 'Receive Stock'}
            </Button>
          </form>
        </div>

        {/* Medicine Catalog & Stock Overview */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex flex-wrap items-center justify-between gap-2">
            <span className="font-bold text-[13px] text-[#202033]">
              Medicine Catalog &amp; Stock Overview ({filteredMedicines.length})
            </span>
            <div className="flex items-center gap-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2.5 top-2.5" />
                <input
                  value={medSearch}
                  onChange={(e) => setMedSearch(e.target.value)}
                  placeholder="Search medicine / code..."
                  className="h-[32px] pl-8 pr-2.5 rounded-[7px] border border-[#dad7e8] text-[12px]"
                />
              </div>
              <select
                value={medFilter}
                onChange={(e) => setMedFilter(e.target.value as 'all' | 'active' | 'low_stock')}
                className="h-[32px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[12px]"
              >
                <option value="all">All Medicines</option>
                <option value="active">Active Only</option>
                <option value="low_stock">Low Stock</option>
              </select>
            </div>
          </div>
          {editingMed && (
            <form onSubmit={handleSaveMedicine} className="p-4 bg-[#f8f7fb] border-b border-[#eae8f1] flex flex-wrap items-end gap-3">
              <div className="text-[12px] font-semibold text-[#202033]">Edit {editingMed.name}</div>
              <input value={editSellPrice} onChange={(e) => setEditSellPrice(e.target.value)} placeholder="Selling Price" className="w-28 h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
              <input type="number" min={0} value={editReorderLevel} onChange={(e) => setEditReorderLevel(Number(e.target.value))} placeholder="Reorder" className="w-24 h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
              <label className="flex items-center gap-1.5 text-[12px]">
                <input type="checkbox" checked={editMedActive} onChange={(e) => setEditMedActive(e.target.checked)} />
                <span>Active</span>
              </label>
              <Button type="submit" size="sm">Save</Button>
              <Button type="button" size="sm" variant="outline" onClick={() => setEditingMed(null)}>Cancel</Button>
            </form>
          )}
          {filteredMedicines.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No medicines found.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Code</th>
                    <th className="py-2.5 px-4">Medicine</th>
                    <th className="py-2.5 px-4">Category</th>
                    <th className="py-2.5 px-4">Stock / Reorder</th>
                    <th className="py-2.5 px-4">Price</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {filteredMedicines.map((m) => (
                    <tr key={m.id}>
                      <td className="py-2.5 px-4 font-mono">{m.medicine_code}</td>
                      <td className="py-2.5 px-4 font-semibold">
                        {m.name} {m.strength}
                        <span className="block text-[10px] font-normal text-[#77778b]">{m.generic_name} · {m.unit}</span>
                      </td>
                      <td className="py-2.5 px-4">{m.category_name || '—'}</td>
                      <td className="py-2.5 px-4">
                        <span className={m.total_stock <= m.reorder_level ? 'font-bold text-[#d95766]' : 'font-semibold'}>
                          {m.total_stock}
                        </span>{' '}
                        <span className="text-[#77778b]">/ {m.reorder_level}</span>
                      </td>
                      <td className="py-2.5 px-4">{m.selling_price}</td>
                      <td className="py-2.5 px-4"><Badge variant={m.is_active ? 'active' : 'inactive'}>{m.is_active ? 'Active' : 'Inactive'}</Badge></td>
                      <td className="py-2.5 px-4 text-right">
                        <Button
                          size="sm"
                          variant="outline"
                          icon={<Pencil className="w-3 h-3" />}
                          onClick={() => {
                            setEditingMed(m);
                            setEditSellPrice(m.selling_price);
                            setEditReorderLevel(m.reorder_level);
                            setEditMedActive(m.is_active);
                          }}
                        >
                          Edit
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Batch Inventory & Expiry Monitoring */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] font-bold text-[13px] text-[#202033]">
            Batch Inventory &amp; Expiry Monitoring ({batches.length})
          </div>
          {batches.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No medicine batches recorded yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Batch #</th>
                    <th className="py-2.5 px-4">Medicine</th>
                    <th className="py-2.5 px-4">Avail / Recv</th>
                    <th className="py-2.5 px-4">Selling Price</th>
                    <th className="py-2.5 px-4">Expiry</th>
                    <th className="py-2.5 px-4">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {batches.map((b) => (
                    <tr key={b.id}>
                      <td className="py-2.5 px-4 font-mono font-semibold">{b.batch_number}</td>
                      <td className="py-2.5 px-4">{b.medicine_name || b.medicine}</td>
                      <td className="py-2.5 px-4 font-semibold">{b.quantity_available} / {b.quantity_received}</td>
                      <td className="py-2.5 px-4">{b.selling_price}</td>
                      <td className="py-2.5 px-4">{b.expiry_date}</td>
                      <td className="py-2.5 px-4">{getBatchExpiryBadge(b.expiry_date)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Stock Transaction Ledger */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] font-bold text-[13px] text-[#202033]">
            Stock Transaction Ledger ({stockTransactions.length})
          </div>
          {stockTransactions.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No stock transactions recorded yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Type</th>
                    <th className="py-2.5 px-4">Medicine</th>
                    <th className="py-2.5 px-4">Batch #</th>
                    <th className="py-2.5 px-4">Qty Change</th>
                    <th className="py-2.5 px-4">Reference</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {stockTransactions.map((tx) => (
                    <tr key={tx.id}>
                      <td className="py-2.5 px-4 uppercase text-[11px] font-semibold">{tx.transaction_type}</td>
                      <td className="py-2.5 px-4">{tx.medicine_name}</td>
                      <td className="py-2.5 px-4 font-mono">{tx.batch_number}</td>
                      <td className={`py-2.5 px-4 font-mono font-semibold ${tx.quantity_change < 0 ? 'text-[#d95766]' : 'text-[#159b72]'}`}>
                        {tx.quantity_change > 0 ? `+${tx.quantity_change}` : tx.quantity_change}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-[11px]">{tx.reference_number || '—'}</td>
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
