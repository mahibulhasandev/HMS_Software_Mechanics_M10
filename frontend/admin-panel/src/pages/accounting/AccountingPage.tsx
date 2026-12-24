import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { BarChart3, BookOpen, Building2, CreditCard, Eye, FileSpreadsheet, FolderKanban, Pencil, Plus, Receipt, RefreshCw, Search, Tags } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';

interface AccountRecord {
  id: string;
  name: string;
  account_type: 'cash' | 'bank' | 'mobile_wallet' | 'card_settlement' | 'petty_cash' | string;
  account_number: string;
  opening_balance?: string;
  is_active: boolean;
}

interface IncomeCategoryRecord {
  id: string;
  hospital_id: string;
  department_id: string | null;
  name: string;
}

interface ExpenseCategoryRecord {
  id: string;
  hospital_id: string;
  name: string;
}

interface ExpenseRecord {
  id: string;
  hospital_id: string;
  expense_category_id: string;
  expense_category_name: string;
  account_id: string;
  account_name: string;
  supplier_id: string | null;
  approved_by_hospital_user_id: string | null;
  amount: string;
  expense_date: string;
  description: string;
  status: 'draft' | 'pending_approval' | 'approved' | 'paid' | 'rejected';
  has_ledger_transaction: boolean;
}

interface TransactionRecord {
  id: string;
  hospital_id: string;
  account_id: string;
  account_name: string;
  income_category_id: string | null;
  income_category_name: string | null;
  expense_category_id: string | null;
  expense_category_name: string | null;
  payment_id: string | null;
  invoice_id: string | null;
  invoice_number: string | null;
  expense_id: string | null;
  reversed_transaction_id: string | null;
  transaction_type: 'income' | 'expense' | 'refund' | 'reversal';
  amount: string;
  transaction_date: string;
  description: string;
}

interface ReportOverviewData {
  gross_income?: string;
  total_refunds?: string;
  net_income?: string;
  total_income: string;
  total_expenses: string;
  net_difference: string;
  excluded_refund_total: string;
  excluded_reversal_total: string;
  refunds_and_reversals_excluded_from_net: boolean;
  total_invoices: number;
  draft_invoices: number;
  issued_invoices: number;
  partially_paid_invoices: number;
  paid_invoices: number;
  voided_invoices: number;
  billed_total: string;
  invoice_amount_paid: string;
  outstanding_invoice_balance: string;
}

interface ReportCategoryBucket {
  category_id: string | null;
  category_name: string;
  total: string;
  count: number;
}

interface ReportIncomeData {
  total_income: string;
  by_category: ReportCategoryBucket[];
}

interface ReportExpensesData {
  total_paid_expenses: string;
  by_category: ReportCategoryBucket[];
  status_breakdown: Array<{ status: string; count: number; total: string }>;
}

interface ReportAccountRow {
  account_id: string;
  name: string;
  account_type: string;
  account_number: string;
  is_active: boolean;
  opening_balance: string;
  income_total: string;
  expense_total: string;
  net_transaction_flow: string;
  derived_balance: string;
  transaction_count: number;
}

interface ReportPeriodicBucket {
  period: string;
  income: string;
  expenses: string;
  net: string;
}

interface InvoiceItemRecord {
  id: string;
  hospital_id: string;
  department_id: string;
  consultation_id: string | null;
  test_order_item_id: string | null;
  medicine_sale_item_id: string | null;
  description: string;
  quantity: number;
  unit_price: string;
  line_total: string;
  status: string;
}

interface PaymentRecord {
  id: string;
  hospital_id: string;
  invoice_id: string;
  account_id: string;
  refunded_payment_id?: string | null;
  amount: string;
  method: string;
  kind: string;
  status: string;
  reference_no: string;
  paid_at: string;
}

interface InvoiceRecord {
  id: string;
  hospital_id: string;
  invoice_number: string;
  patient_id: string | null;
  patient_visit_id: string | null;
  subtotal: string;
  discount: string;
  total: string;
  amount_paid: string;
  outstanding_balance: string;
  status: string;
  issued_at: string;
  void_reason?: string;
  voided_by_hospital_user_id?: string | null;
  voided_at?: string | null;
  items: InvoiceItemRecord[];
  payments: PaymentRecord[];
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

  // Create invoice
  const [selectedVisitId, setSelectedVisitId] = useState('');
  const [discount, setDiscount] = useState('0.00');
  const [submittingCreate, setSubmittingCreate] = useState(false);

  // Charge posting
  const [activeInvoiceId, setActiveInvoiceId] = useState<string | null>(null);
  const [chargeType, setChargeType] = useState<'consultation' | 'diagnostic' | 'pharmacy'>('consultation');
  const [sourceRecordId, setSourceRecordId] = useState('');
  const [departmentId, setDepartmentId] = useState('');
  const [submittingCharge, setSubmittingCharge] = useState(false);

  // Invoice issuing
  const [issuingInvoiceId, setIssuingInvoiceId] = useState<string | null>(null);

  // Payment recording
  const [paymentInvoice, setPaymentInvoice] = useState<InvoiceRecord | null>(null);
  const [accountId, setAccountId] = useState('');
  const [payAmount, setPayAmount] = useState('');
  const [payMethod, setPayMethod] = useState<'cash' | 'card' | 'bank_transfer' | 'mobile_wallet'>('cash');
  const [referenceNo, setReferenceNo] = useState('');
  const [paymentIdempotencyKey, setPaymentIdempotencyKey] = useState('');
  const [submittingPayment, setSubmittingPayment] = useState(false);

  // Search & filters
  const [invoiceSearch, setInvoiceSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [visitFilter, setVisitFilter] = useState('');
  const [appliedFilters, setAppliedFilters] = useState({ status: '', patient_visit_id: '' });

  // Invoice detail view
  const [selectedInvoiceDetail, setSelectedInvoiceDetail] = useState<InvoiceRecord | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  // Account & Category Management
  const [incomeCategories, setIncomeCategories] = useState<IncomeCategoryRecord[]>([]);
  const [expenseCategories, setExpenseCategories] = useState<ExpenseCategoryRecord[]>([]);

  const [editingAccount, setEditingAccount] = useState<AccountRecord | null>(null);
  const [acctName, setAcctName] = useState('');
  const [acctType, setAcctType] = useState<'cash' | 'bank' | 'mobile_wallet' | 'card_settlement' | 'petty_cash'>('cash');
  const [acctNumber, setAcctNumber] = useState('');
  const [acctOpeningBalance, setAcctOpeningBalance] = useState('0.00');
  const [acctActive, setAcctActive] = useState(true);
  const [submittingAccount, setSubmittingAccount] = useState(false);

  const [editingIncomeCat, setEditingIncomeCat] = useState<IncomeCategoryRecord | null>(null);
  const [incCatName, setIncCatName] = useState('');
  const [incCatDeptId, setIncCatDeptId] = useState('');
  const [submittingIncomeCat, setSubmittingIncomeCat] = useState(false);

  const [editingExpenseCat, setEditingExpenseCat] = useState<ExpenseCategoryRecord | null>(null);
  const [expCatName, setExpCatName] = useState('');
  const [submittingExpenseCat, setSubmittingExpenseCat] = useState(false);

  // Phase 3: Expense Management
  const [expenses, setExpenses] = useState<ExpenseRecord[]>([]);
  const [editingExpense, setEditingExpense] = useState<ExpenseRecord | null>(null);
  const [expCategoryId, setExpCategoryId] = useState('');
  const [expAccountId, setExpAccountId] = useState('');
  const [expAmount, setExpAmount] = useState('');
  const [expDate, setExpDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [expDescription, setExpDescription] = useState('');
  const [expInitialStatus, setExpInitialStatus] = useState<'draft' | 'pending_approval'>('draft');
  const [submittingExpense, setSubmittingExpense] = useState(false);
  const [transitioningExpenseId, setTransitioningExpenseId] = useState<string | null>(null);
  const [expenseSearch, setExpenseSearch] = useState('');
  const [expenseStatusFilter, setExpenseStatusFilter] = useState('');
  const [expenseCategoryFilter, setExpenseCategoryFilter] = useState('');
  const [selectedExpenseDetail, setSelectedExpenseDetail] = useState<ExpenseRecord | null>(null);
  const [expenseDetailLoading, setExpenseDetailLoading] = useState(false);
  const [expenseDetailError, setExpenseDetailError] = useState<string | null>(null);

  // Phase 4: Transaction Ledger (strictly read-only)
  const [transactions, setTransactions] = useState<TransactionRecord[]>([]);
  const [txTotalCount, setTxTotalCount] = useState(0);
  const [txPage, setTxPage] = useState(1);
  const [txLoading, setTxLoading] = useState(false);
  const [txError, setTxError] = useState<string | null>(null);
  const [txSearchInput, setTxSearchInput] = useState('');
  const [txTypeInput, setTxTypeInput] = useState('');
  const [txAccountInput, setTxAccountInput] = useState('');
  const [txDateFromInput, setTxDateFromInput] = useState('');
  const [txDateToInput, setTxDateToInput] = useState('');
  const [appliedTxFilters, setAppliedTxFilters] = useState({
    search: '',
    transaction_type: '',
    account_id: '',
    date_from: '',
    date_to: '',
  });
  const [selectedTxDetail, setSelectedTxDetail] = useState<TransactionRecord | null>(null);
  const [txDetailLoading, setTxDetailLoading] = useState(false);
  const [txDetailError, setTxDetailError] = useState<string | null>(null);

  // Phase 5: Financial Reports & Dashboard
  const [reportPeriodInput, setReportPeriodInput] = useState<'daily' | 'monthly' | 'yearly'>('monthly');
  const [reportDateFromInput, setReportDateFromInput] = useState('');
  const [reportDateToInput, setReportDateToInput] = useState('');
  const [reportAccountInput, setReportAccountInput] = useState('');
  const [reportCategoryInput, setReportCategoryInput] = useState('');
  const [appliedReportFilters, setAppliedReportFilters] = useState({
    period: 'monthly' as 'daily' | 'monthly' | 'yearly',
    date_from: '',
    date_to: '',
    account_id: '',
    category_id: '',
  });
  const [reportOverview, setReportOverview] = useState<ReportOverviewData | null>(null);
  const [reportIncome, setReportIncome] = useState<ReportIncomeData | null>(null);
  const [reportExpenses, setReportExpenses] = useState<ReportExpensesData | null>(null);
  const [reportAccounts, setReportAccounts] = useState<ReportAccountRow[]>([]);
  const [reportPeriodic, setReportPeriodic] = useState<ReportPeriodicBucket[]>([]);
  const [reportsLoading, setReportsLoading] = useState(false);
  const [reportsError, setReportsError] = useState<string | null>(null);

  // Phase 6: Payment Refund & Invoice Void
  const [refundTargetPayment, setRefundTargetPayment] = useState<{
    payment: PaymentRecord;
    invoiceNumber: string;
    remainingRefundable: string;
  } | null>(null);
  const [refundAmount, setRefundAmount] = useState('');
  const [refundReferenceNo, setRefundReferenceNo] = useState('');
  const [refundDescription, setRefundDescription] = useState('');
  const [refundConfirmed, setRefundConfirmed] = useState(false);
  const [refundIdempotencyKey, setRefundIdempotencyKey] = useState('');
  const [submittingRefund, setSubmittingRefund] = useState(false);

  const [voidTargetInvoice, setVoidTargetInvoice] = useState<InvoiceRecord | null>(null);
  const [voidReason, setVoidReason] = useState('');
  const [voidConfirmed, setVoidConfirmed] = useState(false);
  const [submittingVoid, setSubmittingVoid] = useState(false);

  const activeHospitalIdRef = useRef<string | null>(activeHospitalId);
  const loadSeqRef = useRef(0);
  const detailSeqRef = useRef(0);
  const expenseDetailSeqRef = useRef(0);
  const txSeqRef = useRef(0);
  const txDetailSeqRef = useRef(0);
  const reportsSeqRef = useRef(0);

  // Reset all hospital-scoped state when switching activeHospitalId and invalidate in-flight requests
  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
    loadSeqRef.current += 1;
    detailSeqRef.current += 1;
    expenseDetailSeqRef.current += 1;
    txSeqRef.current += 1;
    txDetailSeqRef.current += 1;
    reportsSeqRef.current += 1;

    setAccounts([]);
    setInvoices([]);
    setVisits([]);
    setDepartments([]);

    setSelectedVisitId('');
    setDiscount('0.00');
    setSubmittingCreate(false);

    setActiveInvoiceId(null);
    setChargeType('consultation');
    setSourceRecordId('');
    setDepartmentId('');
    setSubmittingCharge(false);

    setIssuingInvoiceId(null);

    setPaymentInvoice(null);
    setAccountId('');
    setPayAmount('');
    setPayMethod('cash');
    setReferenceNo('');
    setPaymentIdempotencyKey('');
    setSubmittingPayment(false);

    setInvoiceSearch('');
    setStatusFilter('');
    setVisitFilter('');
    setAppliedFilters({ status: '', patient_visit_id: '' });

    setSelectedInvoiceDetail(null);
    setDetailLoading(false);
    setDetailError(null);

    setIncomeCategories([]);
    setExpenseCategories([]);
    setEditingAccount(null);
    setAcctName('');
    setAcctType('cash');
    setAcctNumber('');
    setAcctOpeningBalance('0.00');
    setAcctActive(true);
    setSubmittingAccount(false);

    setEditingIncomeCat(null);
    setIncCatName('');
    setIncCatDeptId('');
    setSubmittingIncomeCat(false);

    setEditingExpenseCat(null);
    setExpCatName('');
    setSubmittingExpenseCat(false);

    setExpenses([]);
    setEditingExpense(null);
    setExpCategoryId('');
    setExpAccountId('');
    setExpAmount('');
    setExpDate(new Date().toISOString().slice(0, 10));
    setExpDescription('');
    setExpInitialStatus('draft');
    setSubmittingExpense(false);
    setTransitioningExpenseId(null);
    setExpenseSearch('');
    setExpenseStatusFilter('');
    setExpenseCategoryFilter('');
    setSelectedExpenseDetail(null);
    setExpenseDetailLoading(false);
    setExpenseDetailError(null);

    setTransactions([]);
    setTxTotalCount(0);
    setTxPage(1);
    setTxLoading(false);
    setTxError(null);
    setTxSearchInput('');
    setTxTypeInput('');
    setTxAccountInput('');
    setTxDateFromInput('');
    setTxDateToInput('');
    setAppliedTxFilters({ search: '', transaction_type: '', account_id: '', date_from: '', date_to: '' });
    setSelectedTxDetail(null);
    setTxDetailLoading(false);
    setTxDetailError(null);

    setReportPeriodInput('monthly');
    setReportDateFromInput('');
    setReportDateToInput('');
    setReportAccountInput('');
    setReportCategoryInput('');
    setAppliedReportFilters({ period: 'monthly', date_from: '', date_to: '', account_id: '', category_id: '' });
    setReportOverview(null);
    setReportIncome(null);
    setReportExpenses(null);
    setReportAccounts([]);
    setReportPeriodic([]);
    setReportsLoading(false);
    setReportsError(null);

    setRefundTargetPayment(null);
    setRefundAmount('');
    setRefundReferenceNo('');
    setRefundDescription('');
    setRefundConfirmed(false);
    setRefundIdempotencyKey('');
    setSubmittingRefund(false);

    setVoidTargetInvoice(null);
    setVoidReason('');
    setVoidConfirmed(false);
    setSubmittingVoid(false);

    setError(null);
    setSuccess(null);
  }, [activeHospitalId]);

  const loadData = useCallback(async () => {
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    const requestHospitalId = activeHospitalId;
    const seq = ++loadSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams();
      if (appliedFilters.status) query.set('status', appliedFilters.status);
      if (appliedFilters.patient_visit_id) query.set('patient_visit_id', appliedFilters.patient_visit_id);
      const queryString = query.toString();
      const invoicePath = `/api/accounting/invoices/${queryString ? `?${queryString}` : ''}`;

      const [aRes, iRes, vRes, dRes, icRes, ecRes, expRes] = await Promise.allSettled([
        apiFetch<AccountRecord[]>('/api/accounting/accounts/?include_inactive=true', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<InvoiceRecord[]>(invoicePath, { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<VisitOption[] | { results: VisitOption[] }>('/api/patient-visits/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<DepartmentOption[] | { results: DepartmentOption[] }>('/api/departments/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<IncomeCategoryRecord[]>('/api/accounting/income-categories/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<ExpenseCategoryRecord[]>('/api/accounting/expense-categories/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<ExpenseRecord[]>('/api/accounting/expenses/', { method: 'GET' }, { hospitalId: requestHospitalId }),
      ]);
      if (activeHospitalIdRef.current !== requestHospitalId || loadSeqRef.current !== seq) return;

      const partialErrors: string[] = [];
      const captureError = (label: string, reason: unknown) => {
        partialErrors.push(`${label}: ${reason instanceof Error ? reason.message : 'Failed to load.'}`);
      };

      if (aRes.status === 'fulfilled') {
        setAccounts(aRes.value);
        const activeAccts = aRes.value.filter((a) => a.is_active);
        if (activeAccts.length > 0) {
          setAccountId((prev) => (prev && activeAccts.some((a) => a.id === prev) ? prev : activeAccts[0].id));
          setExpAccountId((prev) => (prev && activeAccts.some((a) => a.id === prev) ? prev : activeAccts[0].id));
        } else {
          setAccountId('');
          setExpAccountId('');
        }
      } else {
        captureError('Accounts', aRes.reason);
      }

      if (iRes.status === 'fulfilled') {
        setInvoices(iRes.value);
      } else {
        captureError('Invoices', iRes.reason);
      }

      if (vRes.status === 'fulfilled') {
        setVisits(unwrapList(vRes.value));
      } else {
        setVisits([]);
        captureError('Patient visits', vRes.reason);
      }

      if (dRes.status === 'fulfilled') {
        const depts = unwrapList(dRes.value);
        setDepartments(depts);
        if (depts.length > 0) setDepartmentId((prev) => prev || depts[0].id);
      } else {
        setDepartments([]);
        captureError('Departments', dRes.reason);
      }

      if (icRes.status === 'fulfilled') {
        setIncomeCategories(icRes.value);
      } else {
        captureError('Income categories', icRes.reason);
      }

      if (ecRes.status === 'fulfilled') {
        setExpenseCategories(ecRes.value);
        if (ecRes.value.length > 0) {
          setExpCategoryId((prev) => (prev && ecRes.value.some((c) => c.id === prev) ? prev : ecRes.value[0].id));
        } else {
          setExpCategoryId('');
        }
      } else {
        captureError('Expense categories', ecRes.reason);
      }

      if (expRes.status === 'fulfilled') {
        setExpenses(expRes.value);
      } else {
        captureError('Expenses', expRes.reason);
      }

      if (partialErrors.length > 0) {
        setError(partialErrors.join(' | '));
      }
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId || loadSeqRef.current !== seq) return;
      setError(err instanceof Error ? err.message : 'Failed to load accounting records.');
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId && loadSeqRef.current === seq) {
        setLoading(false);
      }
    }
  }, [activeHospitalId, appliedFilters]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const loadTransactions = useCallback(async () => {
    if (!activeHospitalId) return;
    const requestHospitalId = activeHospitalId;
    const seq = ++txSeqRef.current;
    setTxLoading(true);
    setTxError(null);
    try {
      const query = new URLSearchParams();
      query.set('page', String(txPage));
      query.set('page_size', '25');
      if (appliedTxFilters.search) query.set('search', appliedTxFilters.search);
      if (appliedTxFilters.transaction_type) query.set('transaction_type', appliedTxFilters.transaction_type);
      if (appliedTxFilters.account_id) query.set('account_id', appliedTxFilters.account_id);
      if (appliedTxFilters.date_from) query.set('date_from', appliedTxFilters.date_from);
      if (appliedTxFilters.date_to) query.set('date_to', appliedTxFilters.date_to);
      const res = await apiFetch<{
        count: number;
        page: number;
        page_size: number;
        results: TransactionRecord[];
      }>(`/api/accounting/transactions/?${query.toString()}`, { method: 'GET' }, { hospitalId: requestHospitalId });
      if (activeHospitalIdRef.current !== requestHospitalId || txSeqRef.current !== seq) return;
      setTransactions(res.results);
      setTxTotalCount(res.count);
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId || txSeqRef.current !== seq) return;
      setTxError(err instanceof Error ? err.message : 'Failed to load transaction ledger.');
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId && txSeqRef.current === seq) {
        setTxLoading(false);
      }
    }
  }, [activeHospitalId, txPage, appliedTxFilters]);

  useEffect(() => {
    void loadTransactions();
  }, [loadTransactions]);

  const loadTransactionDetail = useCallback(
    async (txId: string) => {
      if (!activeHospitalId) return;
      const requestHospitalId = activeHospitalId;
      const seq = ++txDetailSeqRef.current;
      setTxDetailLoading(true);
      setTxDetailError(null);
      try {
        const detail = await apiFetch<TransactionRecord>(
          `/api/accounting/transactions/${txId}/`,
          { method: 'GET' },
          { hospitalId: requestHospitalId }
        );
        if (activeHospitalIdRef.current !== requestHospitalId || txDetailSeqRef.current !== seq) return;
        setSelectedTxDetail(detail);
      } catch (err) {
        if (activeHospitalIdRef.current !== requestHospitalId || txDetailSeqRef.current !== seq) return;
        setTxDetailError(err instanceof Error ? err.message : 'Failed to load transaction details.');
      } finally {
        if (activeHospitalIdRef.current === requestHospitalId && txDetailSeqRef.current === seq) {
          setTxDetailLoading(false);
        }
      }
    },
    [activeHospitalId]
  );

  const loadInvoiceDetail = useCallback(
    async (invoiceId: string) => {
      if (!activeHospitalId) return;
      const requestHospitalId = activeHospitalId;
      const seq = ++detailSeqRef.current;
      setDetailLoading(true);
      setDetailError(null);
      try {
        const detail = await apiFetch<InvoiceRecord>(
          `/api/accounting/invoices/${invoiceId}/`,
          { method: 'GET' },
          { hospitalId: requestHospitalId }
        );
        if (activeHospitalIdRef.current !== requestHospitalId || detailSeqRef.current !== seq) return;
        setSelectedInvoiceDetail(detail);
      } catch (err) {
        if (activeHospitalIdRef.current !== requestHospitalId || detailSeqRef.current !== seq) return;
        setDetailError(err instanceof Error ? err.message : 'Failed to load invoice details.');
      } finally {
        if (activeHospitalIdRef.current === requestHospitalId && detailSeqRef.current === seq) {
          setDetailLoading(false);
        }
      }
    },
    [activeHospitalId]
  );

  const visitById = useMemo(() => {
    const map = new Map<string, VisitOption>();
    visits.forEach((v) => map.set(v.id, v));
    return map;
  }, [visits]);

  const filteredInvoices = useMemo(() => {
    const q = invoiceSearch.trim().toLowerCase();
    if (!q) return invoices;
    return invoices.filter((inv) => {
      const visitNumber = inv.patient_visit_id ? (visitById.get(inv.patient_visit_id)?.visit_number || '') : '';
      return (
        inv.invoice_number.toLowerCase().includes(q) ||
        (inv.patient_id || '').toLowerCase().includes(q) ||
        (inv.patient_visit_id || '').toLowerCase().includes(q) ||
        visitNumber.toLowerCase().includes(q)
      );
    });
  }, [invoices, invoiceSearch, visitById]);

  const handleCreateInvoice = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !selectedVisitId || submittingCreate) return;
    const parsedDiscount = Number(discount || '0');
    if (!Number.isFinite(parsedDiscount) || parsedDiscount < 0) {
      setError('Discount must be a valid non-negative amount.');
      return;
    }
    setSubmittingCreate(true);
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
    } finally {
      setSubmittingCreate(false);
    }
  };

  const handleIssueInvoice = async (invoiceId: string) => {
    if (!activeHospitalId || issuingInvoiceId) return;
    setIssuingInvoiceId(invoiceId);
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
      if (selectedInvoiceDetail?.id === invoiceId) {
        void loadInvoiceDetail(invoiceId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to issue invoice.');
    } finally {
      setIssuingInvoiceId(null);
    }
  };

  const handlePostCharge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !activeInvoiceId || !sourceRecordId.trim() || !departmentId || submittingCharge) return;
    setSubmittingCharge(true);
    setError(null);
    setSuccess(null);
    const keyMap = {
      consultation: 'consultation_id',
      diagnostic: 'test_order_id',
      pharmacy: 'medicine_sale_id',
    };
    const targetInvoiceId = activeInvoiceId;
    try {
      await apiFetch(
        `/api/accounting/invoices/${targetInvoiceId}/charges/${chargeType}/`,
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
      if (selectedInvoiceDetail?.id === targetInvoiceId) {
        void loadInvoiceDetail(targetInvoiceId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to post charge.');
    } finally {
      setSubmittingCharge(false);
    }
  };

  const resetAccountForm = () => {
    setEditingAccount(null);
    setAcctName('');
    setAcctType('cash');
    setAcctNumber('');
    setAcctOpeningBalance('0.00');
    setAcctActive(true);
  };

  const handleSaveAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingAccount) return;
    const trimmedName = acctName.trim();
    const trimmedNumber = acctNumber.trim();
    const parsedBalance = Number(acctOpeningBalance || '0');
    if (!trimmedName || !trimmedNumber) {
      setError('Account name and account number are required.');
      return;
    }
    if (!Number.isFinite(parsedBalance) || parsedBalance < 0) {
      setError('Opening balance must be a valid non-negative amount.');
      return;
    }
    setSubmittingAccount(true);
    setError(null);
    setSuccess(null);
    try {
      const payload = {
        name: trimmedName,
        account_type: acctType,
        account_number: trimmedNumber,
        opening_balance: acctOpeningBalance || '0.00',
        is_active: acctActive,
      };
      if (editingAccount) {
        await apiFetch(
          `/api/accounting/accounts/${editingAccount.id}/`,
          { method: 'PATCH', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Account "${trimmedName}" updated.`);
      } else {
        await apiFetch(
          '/api/accounting/accounts/',
          { method: 'POST', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Account "${trimmedName}" created.`);
      }
      resetAccountForm();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save account.');
    } finally {
      setSubmittingAccount(false);
    }
  };

  const handleToggleAccountActive = async (acct: AccountRecord) => {
    if (!activeHospitalId || submittingAccount) return;
    setSubmittingAccount(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/accounting/accounts/${acct.id}/`,
        { method: 'PATCH', body: JSON.stringify({ is_active: !acct.is_active }) },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Account "${acct.name}" ${acct.is_active ? 'deactivated' : 'activated'}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update account status.');
    } finally {
      setSubmittingAccount(false);
    }
  };

  const handleSaveIncomeCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingIncomeCat) return;
    const trimmed = incCatName.trim();
    if (!trimmed) {
      setError('Income category name is required.');
      return;
    }
    setSubmittingIncomeCat(true);
    setError(null);
    setSuccess(null);
    try {
      const payload = {
        name: trimmed,
        department_id: incCatDeptId || null,
      };
      if (editingIncomeCat) {
        await apiFetch(
          `/api/accounting/income-categories/${editingIncomeCat.id}/`,
          { method: 'PATCH', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Income category "${trimmed}" updated.`);
      } else {
        await apiFetch(
          '/api/accounting/income-categories/',
          { method: 'POST', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Income category "${trimmed}" created.`);
      }
      setEditingIncomeCat(null);
      setIncCatName('');
      setIncCatDeptId('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save income category.');
    } finally {
      setSubmittingIncomeCat(false);
    }
  };

  const handleSaveExpenseCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingExpenseCat) return;
    const trimmed = expCatName.trim();
    if (!trimmed) {
      setError('Expense category name is required.');
      return;
    }
    setSubmittingExpenseCat(true);
    setError(null);
    setSuccess(null);
    try {
      const payload = { name: trimmed };
      if (editingExpenseCat) {
        await apiFetch(
          `/api/accounting/expense-categories/${editingExpenseCat.id}/`,
          { method: 'PATCH', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Expense category "${trimmed}" updated.`);
      } else {
        await apiFetch(
          '/api/accounting/expense-categories/',
          { method: 'POST', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Expense category "${trimmed}" created.`);
      }
      setEditingExpenseCat(null);
      setExpCatName('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save expense category.');
    } finally {
      setSubmittingExpenseCat(false);
    }
  };

  const loadExpenseDetail = useCallback(
    async (expenseId: string) => {
      if (!activeHospitalId) return;
      const requestHospitalId = activeHospitalId;
      const seq = ++expenseDetailSeqRef.current;
      setExpenseDetailLoading(true);
      setExpenseDetailError(null);
      try {
        const detail = await apiFetch<ExpenseRecord>(
          `/api/accounting/expenses/${expenseId}/`,
          { method: 'GET' },
          { hospitalId: requestHospitalId }
        );
        if (activeHospitalIdRef.current !== requestHospitalId || expenseDetailSeqRef.current !== seq) return;
        setSelectedExpenseDetail(detail);
      } catch (err) {
        if (activeHospitalIdRef.current !== requestHospitalId || expenseDetailSeqRef.current !== seq) return;
        setExpenseDetailError(err instanceof Error ? err.message : 'Failed to load expense details.');
      } finally {
        if (activeHospitalIdRef.current === requestHospitalId && expenseDetailSeqRef.current === seq) {
          setExpenseDetailLoading(false);
        }
      }
    },
    [activeHospitalId]
  );

  const resetExpenseForm = () => {
    setEditingExpense(null);
    setExpAmount('');
    setExpDescription('');
    setExpDate(new Date().toISOString().slice(0, 10));
    setExpInitialStatus('draft');
  };

  const handleSaveExpense = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingExpense) return;
    if (!expCategoryId || !expAccountId) {
      setError('Select an expense category and active account.');
      return;
    }
    const parsedAmount = Number(expAmount);
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setError('Expense amount must be greater than zero.');
      return;
    }
    const trimmedDesc = expDescription.trim();
    if (!trimmedDesc || !expDate) {
      setError('Expense date and description are required.');
      return;
    }
    setSubmittingExpense(true);
    setError(null);
    setSuccess(null);
    try {
      if (editingExpense) {
        await apiFetch(
          `/api/accounting/expenses/${editingExpense.id}/`,
          {
            method: 'PATCH',
            body: JSON.stringify({
              expense_category_id: expCategoryId,
              account_id: expAccountId,
              amount: expAmount,
              expense_date: expDate,
              description: trimmedDesc,
            }),
          },
          { hospitalId: activeHospitalId }
        );
        setSuccess('Expense updated.');
        if (selectedExpenseDetail?.id === editingExpense.id) {
          void loadExpenseDetail(editingExpense.id);
        }
      } else {
        await apiFetch(
          '/api/accounting/expenses/',
          {
            method: 'POST',
            body: JSON.stringify({
              expense_category_id: expCategoryId,
              account_id: expAccountId,
              amount: expAmount,
              expense_date: expDate,
              description: trimmedDesc,
              status: expInitialStatus,
            }),
          },
          { hospitalId: activeHospitalId }
        );
        setSuccess('Expense recorded.');
      }
      resetExpenseForm();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save expense.');
    } finally {
      setSubmittingExpense(false);
    }
  };

  const handleTransitionExpenseStatus = async (
    expenseId: string,
    targetStatus: 'pending_approval' | 'approved' | 'paid' | 'rejected'
  ) => {
    if (!activeHospitalId || transitioningExpenseId) return;
    setTransitioningExpenseId(expenseId);
    setError(null);
    setSuccess(null);
    try {
      const updated = await apiFetch<ExpenseRecord>(
        `/api/accounting/expenses/${expenseId}/transition-status/`,
        { method: 'POST', body: JSON.stringify({ status: targetStatus }) },
        { hospitalId: activeHospitalId }
      );
      setSuccess(
        targetStatus === 'paid'
          ? `Expense marked paid and posted to ledger.`
          : `Expense status updated to ${updated.status.replace('_', ' ')}.`
      );
      await loadData();
      if (selectedExpenseDetail?.id === expenseId) {
        void loadExpenseDetail(expenseId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update expense status.');
    } finally {
      setTransitioningExpenseId(null);
    }
  };

  const filteredExpenses = useMemo(() => {
    const q = expenseSearch.trim().toLowerCase();
    return expenses.filter((exp) => {
      if (expenseStatusFilter && exp.status !== expenseStatusFilter) return false;
      if (expenseCategoryFilter && exp.expense_category_id !== expenseCategoryFilter) return false;
      if (!q) return true;
      return (
        exp.description.toLowerCase().includes(q) ||
        exp.expense_category_name.toLowerCase().includes(q) ||
        exp.account_name.toLowerCase().includes(q)
      );
    });
  }, [expenses, expenseSearch, expenseStatusFilter, expenseCategoryFilter]);

  const openPaymentForm = (inv: InvoiceRecord) => {
    setPaymentInvoice(inv);
    setPayAmount(inv.outstanding_balance);
    setReferenceNo('');
    setPaymentIdempotencyKey(crypto.randomUUID());
  };

  const handleRecordPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !paymentInvoice || !accountId || submittingPayment) return;
    const parsedAmount = Number(payAmount);
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setError('Payment amount must be greater than zero.');
      return;
    }
    const targetInvoiceId = paymentInvoice.id;
    const idempotencyKey = paymentIdempotencyKey || crypto.randomUUID();
    if (!paymentIdempotencyKey) setPaymentIdempotencyKey(idempotencyKey);

    setSubmittingPayment(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/accounting/invoices/${targetInvoiceId}/payments/`,
        {
          method: 'POST',
          body: JSON.stringify({
            account_id: accountId,
            amount: payAmount,
            method: payMethod,
            idempotency_key: idempotencyKey,
            reference_no: referenceNo.trim(),
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Payment of ${payAmount} recorded for ${paymentInvoice.invoice_number}.`);
      setPaymentInvoice(null);
      setPayAmount('');
      setReferenceNo('');
      setPaymentIdempotencyKey('');
      await loadData();
      if (selectedInvoiceDetail?.id === targetInvoiceId) {
        void loadInvoiceDetail(targetInvoiceId);
      }
      void loadReports();
      void loadTransactions();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record payment.');
    } finally {
      setSubmittingPayment(false);
    }
  };

  const openRefundForm = (pmt: PaymentRecord, invoiceNumber: string, remainingRefundable: number) => {
    const remainingStr = remainingRefundable.toFixed(2);
    setRefundTargetPayment({ payment: pmt, invoiceNumber, remainingRefundable: remainingStr });
    setRefundAmount(remainingStr);
    setRefundReferenceNo('');
    setRefundDescription('');
    setRefundConfirmed(false);
    setRefundIdempotencyKey(crypto.randomUUID());
  };

  const handleRecordRefund = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !refundTargetPayment || submittingRefund) return;
    const parsedAmount = Number(refundAmount);
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setError('Refund amount must be greater than zero.');
      return;
    }
    if (!refundConfirmed) {
      setError('Confirm that this refund was issued externally before recording it.');
      return;
    }
    const targetPayment = refundTargetPayment.payment;
    const idempotencyKey = refundIdempotencyKey || crypto.randomUUID();
    if (!refundIdempotencyKey) setRefundIdempotencyKey(idempotencyKey);

    setSubmittingRefund(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/accounting/payments/${targetPayment.id}/refund/`,
        {
          method: 'POST',
          body: JSON.stringify({
            amount: refundAmount,
            idempotency_key: idempotencyKey,
            reference_no: refundReferenceNo.trim(),
            description: refundDescription.trim(),
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Confirmed refund of ${refundAmount} recorded for ${refundTargetPayment.invoiceNumber}.`);
      setRefundTargetPayment(null);
      setRefundAmount('');
      setRefundReferenceNo('');
      setRefundDescription('');
      setRefundConfirmed(false);
      setRefundIdempotencyKey('');
      await loadData();
      if (selectedInvoiceDetail?.id === targetPayment.invoice_id) {
        void loadInvoiceDetail(targetPayment.invoice_id);
      }
      void loadReports();
      void loadTransactions();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record refund.');
    } finally {
      setSubmittingRefund(false);
    }
  };

  const handleVoidInvoice = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !voidTargetInvoice || submittingVoid) return;
    const trimmedReason = voidReason.trim();
    if (!trimmedReason) {
      setError('A void reason is required.');
      return;
    }
    if (!voidConfirmed) {
      setError('Confirm voiding this invoice before submitting.');
      return;
    }
    const targetId = voidTargetInvoice.id;
    setSubmittingVoid(true);
    setError(null);
    setSuccess(null);
    try {
      const updated = await apiFetch<InvoiceRecord>(
        `/api/accounting/invoices/${targetId}/void/`,
        { method: 'POST', body: JSON.stringify({ void_reason: trimmedReason }) },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Invoice ${updated.invoice_number} voided.`);
      setVoidTargetInvoice(null);
      setVoidReason('');
      setVoidConfirmed(false);
      await loadData();
      if (selectedInvoiceDetail?.id === targetId) {
        void loadInvoiceDetail(targetId);
      }
      void loadReports();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to void invoice.');
    } finally {
      setSubmittingVoid(false);
    }
  };

  const loadReports = useCallback(async () => {
    if (!activeHospitalId) return;
    const requestHospitalId = activeHospitalId;
    const seq = ++reportsSeqRef.current;
    setReportsLoading(true);
    setReportsError(null);
    try {
      const dateParams = new URLSearchParams();
      if (appliedReportFilters.date_from) dateParams.set('date_from', appliedReportFilters.date_from);
      if (appliedReportFilters.date_to) dateParams.set('date_to', appliedReportFilters.date_to);
      const dateQs = dateParams.toString();

      const filterParams = new URLSearchParams(dateParams);
      if (appliedReportFilters.account_id) filterParams.set('account_id', appliedReportFilters.account_id);
      if (appliedReportFilters.category_id) filterParams.set('category_id', appliedReportFilters.category_id);
      const filterQs = filterParams.toString();

      const periodicParams = new URLSearchParams(dateParams);
      periodicParams.set('period', appliedReportFilters.period);
      if (appliedReportFilters.account_id) periodicParams.set('account_id', appliedReportFilters.account_id);

      const [ovRes, incRes, expRes, acctRes, perRes] = await Promise.all([
        apiFetch<ReportOverviewData>(`/api/accounting/reports/overview/${dateQs ? `?${dateQs}` : ''}`, { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<ReportIncomeData>(`/api/accounting/reports/income/${filterQs ? `?${filterQs}` : ''}`, { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<ReportExpensesData>(`/api/accounting/reports/expenses/${filterQs ? `?${filterQs}` : ''}`, { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<{ accounts: ReportAccountRow[] }>(`/api/accounting/reports/accounts/${dateQs ? `?${dateQs}` : ''}`, { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<{ period: string; series: ReportPeriodicBucket[] }>(`/api/accounting/reports/periodic/?${periodicParams.toString()}`, { method: 'GET' }, { hospitalId: requestHospitalId }),
      ]);
      if (activeHospitalIdRef.current !== requestHospitalId || reportsSeqRef.current !== seq) return;
      setReportOverview(ovRes);
      setReportIncome(incRes);
      setReportExpenses(expRes);
      setReportAccounts(acctRes.accounts);
      setReportPeriodic(perRes.series);
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId || reportsSeqRef.current !== seq) return;
      setReportsError(err instanceof Error ? err.message : 'Failed to load financial reports.');
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId && reportsSeqRef.current === seq) {
        setReportsLoading(false);
      }
    }
  }, [activeHospitalId, appliedReportFilters]);

  useEffect(() => {
    void loadReports();
  }, [loadReports]);

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Accounting & Billing"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex flex-wrap items-center justify-between gap-3">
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

        {/* Phase 5: Financial Reports & Dashboard */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#eae8f1] pb-3">
            <div className="flex items-center gap-2 font-bold text-[14px] text-[#202033]">
              <BarChart3 className="w-4 h-4 text-[#6d4aff]" />
              <span>Financial Reports &amp; Dashboard</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select aria-label="Report period" value={reportPeriodInput} onChange={(e) => setReportPeriodInput(e.target.value as 'daily' | 'monthly' | 'yearly')} className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]">
                <option value="daily">Daily</option>
                <option value="monthly">Monthly</option>
                <option value="yearly">Yearly</option>
              </select>
              <input type="date" aria-label="Report date from" value={reportDateFromInput} onChange={(e) => setReportDateFromInput(e.target.value)} className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] text-[11px]" />
              <input type="date" aria-label="Report date to" value={reportDateToInput} onChange={(e) => setReportDateToInput(e.target.value)} className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] text-[11px]" />
              <select aria-label="Report account filter" value={reportAccountInput} onChange={(e) => setReportAccountInput(e.target.value)} className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]">
                <option value="">All Accounts</option>
                {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select>
              <select aria-label="Report category filter" value={reportCategoryInput} onChange={(e) => setReportCategoryInput(e.target.value)} className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]">
                <option value="">All Categories</option>
                {incomeCategories.map((c) => <option key={`inc-${c.id}`} value={c.id}>Income: {c.name}</option>)}
                {expenseCategories.map((c) => <option key={`exp-${c.id}`} value={c.id}>Expense: {c.name}</option>)}
              </select>
              <Button
                size="sm"
                onClick={() =>
                  setAppliedReportFilters({
                    period: reportPeriodInput,
                    date_from: reportDateFromInput,
                    date_to: reportDateToInput,
                    account_id: reportAccountInput,
                    category_id: reportCategoryInput,
                  })
                }
              >
                Apply
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setReportPeriodInput('monthly');
                  setReportDateFromInput('');
                  setReportDateToInput('');
                  setReportAccountInput('');
                  setReportCategoryInput('');
                  setAppliedReportFilters({ period: 'monthly', date_from: '', date_to: '', account_id: '', category_id: '' });
                }}
              >
                Clear
              </Button>
              <Button size="sm" variant="outline" icon={<RefreshCw className="w-3 h-3" />} onClick={() => void loadReports()}>
                Refresh
              </Button>
            </div>
          </div>

          {reportsError && (
            <div className="p-2.5 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px] flex items-center justify-between">
              <span>{reportsError}</span>
              <Button size="sm" variant="outline" onClick={() => void loadReports()}>Retry</Button>
            </div>
          )}

          {reportsLoading && !reportOverview ? (
            <div className="p-4 text-center text-[12px] text-[#77778b]">Loading financial reports...</div>
          ) : reportOverview ? (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <div className="p-3.5 rounded-[10px] bg-[#eefaf6] border border-[#cdeee3]">
                  <div className="text-[10px] font-semibold uppercase text-[#159b72]">Net Cash Income</div>
                  <div className="text-[20px] font-bold text-[#202033] mt-1">{reportOverview.total_income}</div>
                  <div className="text-[10px] text-[#55556b] mt-1">
                    Gross: {reportOverview.gross_income ?? reportOverview.total_income} · Refunds: {reportOverview.total_refunds ?? '0.00'} · Billed: {reportOverview.billed_total}
                  </div>
                </div>
                <div className="p-3.5 rounded-[10px] bg-[#fdf2f3] border border-[#f8d7da]">
                  <div className="text-[10px] font-semibold uppercase text-[#d95766]">Total Paid Expenses</div>
                  <div className="text-[20px] font-bold text-[#202033] mt-1">{reportOverview.total_expenses}</div>
                  <div className="text-[10px] text-[#55556b] mt-1">Posted EXPENSE ledger entries</div>
                </div>
                <div className="p-3.5 rounded-[10px] bg-[#f5f3ff] border border-[#ddd6fe]">
                  <div className="text-[10px] font-semibold uppercase text-[#6d4aff]">Net Difference</div>
                  <div className="text-[20px] font-bold text-[#202033] mt-1">{reportOverview.net_difference}</div>
                  <div className="text-[10px] text-[#55556b] mt-1">Net Income minus Paid Expenses</div>
                </div>
                <div className="p-3.5 rounded-[10px] bg-[#f8f7fb] border border-[#eae8f1]">
                  <div className="text-[10px] font-semibold uppercase text-[#77778b]">Outstanding Invoices</div>
                  <div className="text-[20px] font-bold text-[#202033] mt-1">{reportOverview.outstanding_invoice_balance}</div>
                  <div className="text-[10px] text-[#55556b] mt-1">
                    {reportOverview.paid_invoices} paid · {reportOverview.partially_paid_invoices} partial · {reportOverview.total_invoices} total
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                {/* Periodic Income vs Expense */}
                <div className="border border-[#eae8f1] rounded-[10px] p-3 space-y-2">
                  <div className="text-[12px] font-bold text-[#202033]">Income vs Expense ({appliedReportFilters.period})</div>
                  {reportPeriodic.length === 0 ? (
                    <div className="text-[11px] text-[#77778b] italic">No periodic data in range.</div>
                  ) : (
                    <div className="space-y-2">
                      {(() => {
                        const maxVal = Math.max(
                          1,
                          ...reportPeriodic.flatMap((b) => [Number(b.income), Number(b.expenses)])
                        );
                        return reportPeriodic.map((b) => (
                          <div key={b.period} className="space-y-1 text-[11px]">
                            <div className="flex justify-between font-medium">
                              <span>{b.period}</span>
                              <span className="text-[#55556b]">Net: {b.net}</span>
                            </div>
                            <div className="h-2 bg-[#f3f2f8] rounded overflow-hidden">
                              <div className="h-full bg-[#159b72]" style={{ width: `${Math.min(100, (Number(b.income) / maxVal) * 100)}%` }} />
                            </div>
                            <div className="h-2 bg-[#f3f2f8] rounded overflow-hidden">
                              <div className="h-full bg-[#d95766]" style={{ width: `${Math.min(100, (Number(b.expenses) / maxVal) * 100)}%` }} />
                            </div>
                            <div className="flex justify-between text-[10px] text-[#77778b]">
                              <span>In: {b.income}</span>
                              <span>Out: {b.expenses}</span>
                            </div>
                          </div>
                        ));
                      })()}
                    </div>
                  )}
                </div>

                {/* Income Category Breakdown */}
                <div className="border border-[#eae8f1] rounded-[10px] p-3 space-y-2">
                  <div className="text-[12px] font-bold text-[#202033]">Income by Category ({reportIncome?.total_income ?? '0.00'})</div>
                  {!reportIncome || reportIncome.by_category.length === 0 ? (
                    <div className="text-[11px] text-[#77778b] italic">No income transactions in range.</div>
                  ) : (
                    <div className="space-y-2">
                      {reportIncome.by_category.map((c) => (
                        <div key={c.category_id ?? 'uncat'} className="text-[11px] space-y-0.5">
                          <div className="flex justify-between">
                            <span className="font-medium">{c.category_name} ({c.count})</span>
                            <span className="font-semibold text-[#159b72]">{c.total}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Expense Category & Status Breakdown */}
                <div className="border border-[#eae8f1] rounded-[10px] p-3 space-y-2">
                  <div className="text-[12px] font-bold text-[#202033]">Paid Expenses by Category ({reportExpenses?.total_paid_expenses ?? '0.00'})</div>
                  {!reportExpenses || reportExpenses.by_category.length === 0 ? (
                    <div className="text-[11px] text-[#77778b] italic">No paid expense transactions in range.</div>
                  ) : (
                    <div className="space-y-1.5">
                      {reportExpenses.by_category.map((c) => (
                        <div key={c.category_id ?? 'uncat'} className="flex justify-between text-[11px]">
                          <span className="font-medium">{c.category_name} ({c.count})</span>
                          <span className="font-semibold text-[#d95766]">{c.total}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {reportExpenses && reportExpenses.status_breakdown.length > 0 && (
                    <div className="pt-2 border-t border-[#eae8f1] space-y-1">
                      <div className="text-[10px] font-semibold uppercase text-[#77778b]">All Expense Statuses</div>
                      {reportExpenses.status_breakdown.map((s) => (
                        <div key={s.status} className="flex justify-between text-[11px]">
                          <span className="capitalize">{s.status.replace('_', ' ')} ({s.count})</span>
                          <span>{s.total}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {/* Account-wise Summary */}
              {reportAccounts.length > 0 && (
                <div className="overflow-x-auto border border-[#eae8f1] rounded-[10px]">
                  <table className="w-full text-left border-collapse text-[11px]">
                    <thead>
                      <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                        <th className="py-2 px-3">Account</th>
                        <th className="py-2 px-3">Type</th>
                        <th className="py-2 px-3">Opening Balance</th>
                        <th className="py-2 px-3">Income</th>
                        <th className="py-2 px-3">Expenses</th>
                        <th className="py-2 px-3">Derived Balance (Indicative)</th>
                        <th className="py-2 px-3">Tx Count</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#eae8f1]">
                      {reportAccounts.map((a) => (
                        <tr key={a.account_id}>
                          <td className="py-2 px-3 font-semibold">{a.name}</td>
                          <td className="py-2 px-3 capitalize">{a.account_type.replace('_', ' ')}</td>
                          <td className="py-2 px-3">{a.opening_balance}</td>
                          <td className="py-2 px-3 text-[#159b72]">{a.income_total}</td>
                          <td className="py-2 px-3 text-[#d95766]">{a.expense_total}</td>
                          <td className="py-2 px-3 font-bold">{a.derived_balance}</td>
                          <td className="py-2 px-3">{a.transaction_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : null}
        </div>

        <form onSubmit={handleCreateInvoice} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <div className="sm:col-span-2">
            <label htmlFor="acct-visit-select" className="block text-[10px] font-semibold text-[#77778b] mb-1">Patient Visit</label>
            <select id="acct-visit-select" required value={selectedVisitId} onChange={(e) => setSelectedVisitId(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="">Select PatientVisit...</option>
              {visits.map((v) => <option key={v.id} value={v.id}>{v.visit_number} ({v.id.slice(0, 8)})</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="acct-discount" className="block text-[10px] font-semibold text-[#77778b] mb-1">Discount</label>
            <input id="acct-discount" type="number" step="0.01" min="0" value={discount} onChange={(e) => setDiscount(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
          </div>
          <Button type="submit" disabled={submittingCreate || !activeHospitalId || !selectedVisitId} icon={<Plus className="w-3.5 h-3.5" />}>
            {submittingCreate ? 'Creating...' : 'Create Visit Invoice'}
          </Button>
        </form>

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-[13px]">
              <FileSpreadsheet className="w-4 h-4 text-[#6d4aff]" />
              <span>Invoices ({filteredInvoices.length} / {invoices.length})</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2 top-2" />
                <input
                  value={invoiceSearch}
                  onChange={(e) => setInvoiceSearch(e.target.value)}
                  placeholder="Search invoice #, visit, patient..."
                  aria-label="Search invoices"
                  className="w-48 h-[30px] pl-7 pr-2 rounded-[7px] border border-[#dad7e8] text-[11px]"
                />
              </div>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by invoice status"
                className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
              >
                <option value="">All Statuses</option>
                <option value="draft">Draft</option>
                <option value="issued">Issued</option>
                <option value="partially_paid">Partially Paid</option>
                <option value="paid">Paid</option>
                <option value="voided">Voided</option>
              </select>
              <select
                value={visitFilter}
                onChange={(e) => setVisitFilter(e.target.value)}
                aria-label="Filter by patient visit"
                className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px] max-w-[180px]"
              >
                <option value="">All Visits</option>
                {visits.map((v) => (
                  <option key={v.id} value={v.id}>{v.visit_number}</option>
                ))}
              </select>
              <Button size="sm" onClick={() => setAppliedFilters({ status: statusFilter, patient_visit_id: visitFilter })}>
                Apply
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setInvoiceSearch('');
                  setStatusFilter('');
                  setVisitFilter('');
                  setAppliedFilters({ status: '', patient_visit_id: '' });
                }}
              >
                Clear
              </Button>
            </div>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading invoices...</div>
          ) : filteredInvoices.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">
              {invoices.length === 0 ? 'No invoices found.' : 'No invoices match the current search or filters.'}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Invoice #</th>
                    <th className="py-2.5 px-4">Visit</th>
                    <th className="py-2.5 px-4">Total</th>
                    <th className="py-2.5 px-4">Paid</th>
                    <th className="py-2.5 px-4">Outstanding</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {filteredInvoices.map((inv) => {
                    const visit = inv.patient_visit_id ? visitById.get(inv.patient_visit_id) : undefined;
                    const isIssuing = issuingInvoiceId === inv.id;
                    return (
                      <tr key={inv.id}>
                        <td className="py-2.5 px-4 font-mono font-semibold">{inv.invoice_number}</td>
                        <td className="py-2.5 px-4 text-[11px] text-[#55556b]">
                          {visit ? visit.visit_number : inv.patient_visit_id ? inv.patient_visit_id.slice(0, 8) : '—'}
                        </td>
                        <td className="py-2.5 px-4">{inv.total}</td>
                        <td className="py-2.5 px-4 text-[#159b72]">{inv.amount_paid}</td>
                        <td className="py-2.5 px-4 font-semibold">{inv.outstanding_balance}</td>
                        <td className="py-2.5 px-4">
                          <Badge variant={inv.status === 'paid' ? 'active' : inv.status === 'voided' ? 'suspended' : 'neutral'}>
                            {inv.status}
                          </Badge>
                        </td>
                        <td className="py-2.5 px-4 text-right">
                          <div className="flex flex-wrap justify-end gap-1.5">
                            <Button
                              size="sm"
                              variant="outline"
                              icon={<Eye className="w-3 h-3" />}
                              onClick={() => void loadInvoiceDetail(inv.id)}
                            >
                              Details
                            </Button>
                            {inv.status === 'draft' && (
                              <>
                                <Button size="sm" variant="outline" onClick={() => setActiveInvoiceId(inv.id)}>
                                  Post Charge
                                </Button>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  disabled={isIssuing}
                                  onClick={() => void handleIssueInvoice(inv.id)}
                                >
                                  {isIssuing ? 'Issuing...' : 'Issue'}
                                </Button>
                              </>
                            )}
                            {inv.status !== 'paid' && inv.status !== 'voided' && (
                              <Button
                                size="sm"
                                variant="primary"
                                icon={<CreditCard className="w-3 h-3" />}
                                onClick={() => openPaymentForm(inv)}
                              >
                                Record Payment
                              </Button>
                            )}
                            {(inv.status === 'draft' || inv.status === 'issued') && Number(inv.amount_paid) === 0 && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => {
                                  setVoidTargetInvoice(inv);
                                  setVoidReason('');
                                  setVoidConfirmed(false);
                                }}
                              >
                                Void
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {(selectedInvoiceDetail || detailLoading || detailError) && (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-4 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#eae8f1] pb-2.5">
              <div>
                <h3 className="text-[14px] font-bold text-[#202033]">
                  Invoice Details {selectedInvoiceDetail ? `— ${selectedInvoiceDetail.invoice_number}` : ''}
                </h3>
                {selectedInvoiceDetail && (
                  <p className="text-[11px] text-[#77778b]">
                    Patient: {selectedInvoiceDetail.patient_id || '—'} · Visit:{' '}
                    {(selectedInvoiceDetail.patient_visit_id && visitById.get(selectedInvoiceDetail.patient_visit_id)?.visit_number) ||
                      selectedInvoiceDetail.patient_visit_id ||
                      '—'}
                  </p>
                )}
              </div>
              <div className="flex gap-2">
                {selectedInvoiceDetail && (
                  <Button
                    size="sm"
                    variant="outline"
                    icon={<RefreshCw className="w-3 h-3" />}
                    onClick={() => void loadInvoiceDetail(selectedInvoiceDetail.id)}
                  >
                    Refresh Details
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setSelectedInvoiceDetail(null);
                    setDetailError(null);
                  }}
                >
                  Close
                </Button>
              </div>
            </div>

            {detailError && (
              <div className="p-2.5 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px] flex items-center justify-between gap-2">
                <span>{detailError}</span>
                {selectedInvoiceDetail && (
                  <Button size="sm" variant="outline" onClick={() => void loadInvoiceDetail(selectedInvoiceDetail.id)}>
                    Retry
                  </Button>
                )}
              </div>
            )}

            {detailLoading ? (
              <div className="p-4 text-center text-[12px] text-[#77778b]">Loading invoice details...</div>
            ) : selectedInvoiceDetail ? (
              <>
                <div className="grid grid-cols-2 sm:grid-cols-6 gap-3 bg-[#f8f7fb] rounded-[8px] p-3 text-[12px]">
                  <div>
                    <div className="text-[10px] text-[#77778b] uppercase font-semibold">Status</div>
                    <Badge variant={selectedInvoiceDetail.status === 'paid' ? 'active' : 'neutral'}>
                      {selectedInvoiceDetail.status}
                    </Badge>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#77778b] uppercase font-semibold">Subtotal</div>
                    <div className="font-semibold">{selectedInvoiceDetail.subtotal}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#77778b] uppercase font-semibold">Discount</div>
                    <div className="font-semibold">{selectedInvoiceDetail.discount}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#77778b] uppercase font-semibold">Total</div>
                    <div className="font-bold text-[#202033]">{selectedInvoiceDetail.total}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#77778b] uppercase font-semibold">Amount Paid</div>
                    <div className="font-semibold text-[#159b72]">{selectedInvoiceDetail.amount_paid}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#77778b] uppercase font-semibold">Outstanding</div>
                    <div className="font-bold text-[#202033]">{selectedInvoiceDetail.outstanding_balance}</div>
                  </div>
                </div>

                {selectedInvoiceDetail.status === 'voided' && (
                  <div className="p-2.5 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[11px] text-[#d95766]">
                    <strong>Voided</strong>
                    {selectedInvoiceDetail.voided_at ? ` at ${new Date(selectedInvoiceDetail.voided_at).toLocaleString()}` : ''}
                    {selectedInvoiceDetail.void_reason ? ` — Reason: ${selectedInvoiceDetail.void_reason}` : ''}
                  </div>
                )}

                <div className="space-y-1.5">
                  <h4 className="text-[12px] font-bold text-[#202033]">Invoice Items ({selectedInvoiceDetail.items.length})</h4>
                  {selectedInvoiceDetail.items.length === 0 ? (
                    <p className="text-[11px] text-[#77778b] italic">No line items posted to this invoice yet.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left border-collapse text-[11px]">
                        <thead>
                          <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                            <th className="py-1.5 px-3">Description</th>
                            <th className="py-1.5 px-3">Qty</th>
                            <th className="py-1.5 px-3">Unit Price</th>
                            <th className="py-1.5 px-3">Line Total</th>
                            <th className="py-1.5 px-3">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#eae8f1]">
                          {selectedInvoiceDetail.items.map((item) => (
                            <tr key={item.id}>
                              <td className="py-1.5 px-3 font-medium">{item.description}</td>
                              <td className="py-1.5 px-3">{item.quantity}</td>
                              <td className="py-1.5 px-3">{item.unit_price}</td>
                              <td className="py-1.5 px-3 font-semibold">{item.line_total}</td>
                              <td className="py-1.5 px-3">{item.status}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                <div className="space-y-1.5">
                  <h4 className="text-[12px] font-bold text-[#202033]">Payment History ({selectedInvoiceDetail.payments.length})</h4>
                  {selectedInvoiceDetail.payments.length === 0 ? (
                    <p className="text-[11px] text-[#77778b] italic">No payments recorded for this invoice yet.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left border-collapse text-[11px]">
                        <thead>
                          <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                            <th className="py-1.5 px-3">Amount</th>
                            <th className="py-1.5 px-3">Method</th>
                            <th className="py-1.5 px-3">Kind</th>
                            <th className="py-1.5 px-3">Status</th>
                            <th className="py-1.5 px-3">Reference #</th>
                            <th className="py-1.5 px-3">Paid At</th>
                            <th className="py-1.5 px-3 text-right">Refund</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#eae8f1]">
                          {selectedInvoiceDetail.payments.map((pmt) => {
                            const refundedSoFar = selectedInvoiceDetail.payments
                              .filter((r) => r.kind === 'refund' && r.refunded_payment_id === pmt.id && r.status === 'completed')
                              .reduce((sum, r) => sum + Number(r.amount), 0);
                            const remainingRefundable = Number(pmt.amount) - refundedSoFar;
                            const canRefund =
                              pmt.kind === 'payment' &&
                              pmt.status === 'completed' &&
                              selectedInvoiceDetail.status !== 'voided' &&
                              remainingRefundable > 0;
                            return (
                              <tr key={pmt.id}>
                                <td className={`py-1.5 px-3 font-semibold ${pmt.kind === 'refund' ? 'text-[#d95766]' : 'text-[#159b72]'}`}>
                                  {pmt.kind === 'refund' ? `-${pmt.amount}` : pmt.amount}
                                </td>
                                <td className="py-1.5 px-3 capitalize">{pmt.method.replace('_', ' ')}</td>
                                <td className="py-1.5 px-3 capitalize">
                                  {pmt.kind}
                                  {pmt.kind === 'refund' && pmt.refunded_payment_id && (
                                    <span className="ml-1 text-[10px] text-[#77778b] font-mono">
                                      (for {pmt.refunded_payment_id.slice(0, 8)})
                                    </span>
                                  )}
                                </td>
                                <td className="py-1.5 px-3">{pmt.status}</td>
                                <td className="py-1.5 px-3 font-mono">{pmt.reference_no || '—'}</td>
                                <td className="py-1.5 px-3">{new Date(pmt.paid_at).toLocaleString()}</td>
                                <td className="py-1.5 px-3 text-right">
                                  {canRefund ? (
                                    <Button
                                      size="sm"
                                      variant="outline"
                                      onClick={() => openRefundForm(pmt, selectedInvoiceDetail.invoice_number, remainingRefundable)}
                                    >
                                      Record Refund ({remainingRefundable.toFixed(2)} left)
                                    </Button>
                                  ) : pmt.kind === 'payment' && refundedSoFar > 0 ? (
                                    <span className="text-[10px] text-[#77778b]">Fully refunded</span>
                                  ) : (
                                    '—'
                                  )}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </>
            ) : null}
          </div>
        )}

        {activeInvoiceId && (
          <form onSubmit={handlePostCharge} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">Post Charge to Invoice {activeInvoiceId}</h3>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
              <select aria-label="Charge type" value={chargeType} onChange={(e) => setChargeType(e.target.value as 'consultation' | 'diagnostic' | 'pharmacy')} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="consultation">Consultation</option>
                <option value="diagnostic">Diagnostic Order</option>
                <option value="pharmacy">Pharmacy Sale</option>
              </select>
              <select aria-label="Department" required value={departmentId} onChange={(e) => setDepartmentId(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">Select Department...</option>
                {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
              <input aria-label="Source record UUID" required value={sourceRecordId} onChange={(e) => setSourceRecordId(e.target.value)} placeholder="Consultation / TestOrder / Sale UUID" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <div className="flex gap-2">
                <Button type="submit" size="sm" disabled={submittingCharge || !sourceRecordId.trim() || !departmentId}>
                  {submittingCharge ? 'Posting...' : 'Post Charge'}
                </Button>
                <Button type="button" size="sm" variant="outline" onClick={() => setActiveInvoiceId(null)}>Cancel</Button>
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
              <select aria-label="Payment account" required value={accountId} onChange={(e) => setAccountId(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">Select Account...</option>
                {accounts.filter((a) => a.is_active).map((a) => <option key={a.id} value={a.id}>{a.name} ({a.account_type})</option>)}
              </select>
              <input aria-label="Payment amount" type="number" step="0.01" min="0.01" required value={payAmount} onChange={(e) => setPayAmount(e.target.value)} placeholder="Amount" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <select aria-label="Payment method" value={payMethod} onChange={(e) => setPayMethod(e.target.value as 'cash' | 'card' | 'bank_transfer' | 'mobile_wallet')} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="cash">Cash</option>
                <option value="card">Card</option>
                <option value="bank_transfer">Bank Transfer</option>
                <option value="mobile_wallet">Mobile Wallet</option>
              </select>
              <input aria-label="Payment reference number" value={referenceNo} onChange={(e) => setReferenceNo(e.target.value)} placeholder="Reference # (optional)" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={submittingPayment || !accountId}>
                {submittingPayment ? 'Submitting...' : 'Submit Payment'}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  setPaymentInvoice(null);
                  setPaymentIdempotencyKey('');
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        )}

        {refundTargetPayment && (
          <form onSubmit={handleRecordRefund} className="bg-white border border-[#f8d7da] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">
              Record Confirmed Refund — {refundTargetPayment.invoiceNumber}
            </h3>
            <p className="text-[11px] text-[#77778b]">
              Original Payment: {refundTargetPayment.payment.amount} ({refundTargetPayment.payment.method}) · Remaining Refundable: <strong>{refundTargetPayment.remainingRefundable}</strong> · Account: Original payment account (locked)
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <input
                aria-label="Refund amount"
                type="number"
                step="0.01"
                min="0.01"
                max={refundTargetPayment.remainingRefundable}
                required
                value={refundAmount}
                onChange={(e) => setRefundAmount(e.target.value)}
                placeholder="Refund amount"
                className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
              />
              <input
                aria-label="Refund reference number"
                value={refundReferenceNo}
                onChange={(e) => setRefundReferenceNo(e.target.value)}
                placeholder="Reference # (optional)"
                className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
              />
              <input
                aria-label="Refund reason or description"
                value={refundDescription}
                onChange={(e) => setRefundDescription(e.target.value)}
                placeholder="Reason / description (optional)"
                className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
              />
            </div>
            <label className="flex items-center gap-2 text-[12px] text-[#202033]">
              <input type="checkbox" checked={refundConfirmed} onChange={(e) => setRefundConfirmed(e.target.checked)} />
              <span>I confirm this refund has been executed externally and should be recorded in the ledger.</span>
            </label>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={submittingRefund || !refundConfirmed}>
                {submittingRefund ? 'Recording Refund...' : 'Confirm & Record Refund'}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  setRefundTargetPayment(null);
                  setRefundIdempotencyKey('');
                  setRefundConfirmed(false);
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        )}

        {voidTargetInvoice && (
          <form onSubmit={handleVoidInvoice} className="bg-white border border-[#f8d7da] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">
              Void Invoice — {voidTargetInvoice.invoice_number} ({voidTargetInvoice.status})
            </h3>
            <p className="text-[11px] text-[#77778b]">
              Voiding marks this unpaid invoice and its active line items as VOIDED while preserving historical records.
            </p>
            <input
              aria-label="Void reason"
              required
              value={voidReason}
              onChange={(e) => setVoidReason(e.target.value)}
              placeholder="Mandatory reason for voiding this invoice..."
              className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
            />
            <label className="flex items-center gap-2 text-[12px] text-[#202033]">
              <input type="checkbox" checked={voidConfirmed} onChange={(e) => setVoidConfirmed(e.target.checked)} />
              <span>I confirm voiding {voidTargetInvoice.invoice_number}.</span>
            </label>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={submittingVoid || !voidConfirmed || !voidReason.trim()}>
                {submittingVoid ? 'Voiding...' : 'Confirm Void Invoice'}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  setVoidTargetInvoice(null);
                  setVoidReason('');
                  setVoidConfirmed(false);
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        )}

        {/* Phase 2: Account Management */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px] text-[#202033]">
            <Building2 className="w-4 h-4 text-[#6d4aff]" />
            <span>Account Management ({accounts.length})</span>
          </div>
          <form onSubmit={handleSaveAccount} className="p-4 bg-[#f8f7fb] border-b border-[#eae8f1] grid grid-cols-1 sm:grid-cols-6 gap-2 items-end">
            <div>
              <label htmlFor="acct-name" className="block text-[10px] font-semibold text-[#77778b] mb-1">Account Name *</label>
              <input id="acct-name" required value={acctName} onChange={(e) => setAcctName(e.target.value)} placeholder="Main Cash Drawer" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
            </div>
            <div>
              <label htmlFor="acct-type" className="block text-[10px] font-semibold text-[#77778b] mb-1">Type *</label>
              <select id="acct-type" value={acctType} onChange={(e) => setAcctType(e.target.value as 'cash' | 'bank' | 'mobile_wallet' | 'card_settlement' | 'petty_cash')} className="w-full h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="cash">Cash</option>
                <option value="bank">Bank</option>
                <option value="mobile_wallet">Mobile Wallet</option>
                <option value="card_settlement">Card Settlement</option>
                <option value="petty_cash">Petty Cash</option>
              </select>
            </div>
            <div>
              <label htmlFor="acct-num" className="block text-[10px] font-semibold text-[#77778b] mb-1">Account # *</label>
              <input id="acct-num" required value={acctNumber} onChange={(e) => setAcctNumber(e.target.value)} placeholder="CASH-001" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
            </div>
            <div>
              <label htmlFor="acct-bal" className="block text-[10px] font-semibold text-[#77778b] mb-1">Opening Balance</label>
              <input id="acct-bal" type="number" step="0.01" min="0" value={acctOpeningBalance} onChange={(e) => setAcctOpeningBalance(e.target.value)} className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
            </div>
            <label className="flex items-center gap-1.5 text-[12px] h-[34px]">
              <input type="checkbox" checked={acctActive} onChange={(e) => setAcctActive(e.target.checked)} />
              <span>Active</span>
            </label>
            <div className="flex gap-1.5">
              <Button type="submit" size="sm" disabled={submittingAccount || !activeHospitalId} icon={<Plus className="w-3.5 h-3.5" />}>
                {submittingAccount ? 'Saving...' : editingAccount ? 'Update' : 'Add Account'}
              </Button>
              {editingAccount && (
                <Button type="button" size="sm" variant="outline" onClick={resetAccountForm}>Cancel</Button>
              )}
            </div>
          </form>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading accounts...</div>
          ) : accounts.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No accounts configured for this hospital yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2 px-4">Name</th>
                    <th className="py-2 px-4">Type</th>
                    <th className="py-2 px-4">Account #</th>
                    <th className="py-2 px-4">Opening Balance</th>
                    <th className="py-2 px-4">Status</th>
                    <th className="py-2 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {accounts.map((acct) => (
                    <tr key={acct.id}>
                      <td className="py-2 px-4 font-semibold text-[#202033]">{acct.name}</td>
                      <td className="py-2 px-4 capitalize">{acct.account_type.replace('_', ' ')}</td>
                      <td className="py-2 px-4 font-mono">{acct.account_number}</td>
                      <td className="py-2 px-4">{acct.opening_balance ?? '0.00'}</td>
                      <td className="py-2 px-4">
                        <Badge variant={acct.is_active ? 'active' : 'inactive'}>
                          {acct.is_active ? 'Active' : 'Inactive'}
                        </Badge>
                      </td>
                      <td className="py-2 px-4 text-right space-x-1.5">
                        <Button
                          size="sm"
                          variant="outline"
                          icon={<Pencil className="w-3 h-3" />}
                          onClick={() => {
                            setEditingAccount(acct);
                            setAcctName(acct.name);
                            setAcctType(acct.account_type as 'cash' | 'bank' | 'mobile_wallet' | 'card_settlement' | 'petty_cash');
                            setAcctNumber(acct.account_number);
                            setAcctOpeningBalance(acct.opening_balance ?? '0.00');
                            setAcctActive(acct.is_active);
                          }}
                        >
                          Edit
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={submittingAccount}
                          onClick={() => void handleToggleAccountActive(acct)}
                        >
                          {acct.is_active ? 'Deactivate' : 'Activate'}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Phase 2: Income & Expense Categories */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Income Categories */}
          <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
            <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px] text-[#202033]">
              <Tags className="w-4 h-4 text-[#6d4aff]" />
              <span>Income Categories ({incomeCategories.length})</span>
            </div>
            <form onSubmit={handleSaveIncomeCategory} className="p-3 bg-[#f8f7fb] border-b border-[#eae8f1] grid grid-cols-1 sm:grid-cols-3 gap-2 items-end">
              <div>
                <label htmlFor="inc-cat-name" className="block text-[10px] font-semibold text-[#77778b] mb-1">Category Name *</label>
                <input id="inc-cat-name" required value={incCatName} onChange={(e) => setIncCatName(e.target.value)} placeholder="OPD Consultation" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
              </div>
              <div>
                <label htmlFor="inc-cat-dept" className="block text-[10px] font-semibold text-[#77778b] mb-1">Department (Optional)</label>
                <select id="inc-cat-dept" value={incCatDeptId} onChange={(e) => setIncCatDeptId(e.target.value)} className="w-full h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                  <option value="">All / Unassigned</option>
                  {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select>
              </div>
              <div className="flex gap-1.5">
                <Button type="submit" size="sm" disabled={submittingIncomeCat || !activeHospitalId} icon={<Plus className="w-3.5 h-3.5" />}>
                  {submittingIncomeCat ? 'Saving...' : editingIncomeCat ? 'Update' : 'Add'}
                </Button>
                {editingIncomeCat && (
                  <Button type="button" size="sm" variant="outline" onClick={() => { setEditingIncomeCat(null); setIncCatName(''); setIncCatDeptId(''); }}>
                    Cancel
                  </Button>
                )}
              </div>
            </form>
            {loading ? (
              <div className="p-6 text-center text-[12px] text-[#77778b]">Loading income categories...</div>
            ) : incomeCategories.length === 0 ? (
              <div className="p-6 text-center text-[12px] text-[#77778b]">No income categories created yet.</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead>
                    <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                      <th className="py-2 px-4">Name</th>
                      <th className="py-2 px-4">Department</th>
                      <th className="py-2 px-4 text-right">Edit</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eae8f1]">
                    {incomeCategories.map((cat) => {
                      const dept = cat.department_id ? departments.find((d) => d.id === cat.department_id) : undefined;
                      return (
                        <tr key={cat.id}>
                          <td className="py-2 px-4 font-medium text-[#202033]">{cat.name}</td>
                          <td className="py-2 px-4 text-[11px] text-[#55556b]">{dept ? dept.name : '—'}</td>
                          <td className="py-2 px-4 text-right">
                            <Button
                              size="sm"
                              variant="outline"
                              icon={<Pencil className="w-3 h-3" />}
                              onClick={() => {
                                setEditingIncomeCat(cat);
                                setIncCatName(cat.name);
                                setIncCatDeptId(cat.department_id || '');
                              }}
                            >
                              Edit
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Expense Categories */}
          <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
            <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px] text-[#202033]">
              <FolderKanban className="w-4 h-4 text-[#6d4aff]" />
              <span>Expense Categories ({expenseCategories.length})</span>
            </div>
            <form onSubmit={handleSaveExpenseCategory} className="p-3 bg-[#f8f7fb] border-b border-[#eae8f1] flex flex-wrap gap-2 items-end">
              <div className="flex-1 min-w-[180px]">
                <label htmlFor="exp-cat-name" className="block text-[10px] font-semibold text-[#77778b] mb-1">Category Name *</label>
                <input id="exp-cat-name" required value={expCatName} onChange={(e) => setExpCatName(e.target.value)} placeholder="Medical Supplies" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
              </div>
              <div className="flex gap-1.5">
                <Button type="submit" size="sm" disabled={submittingExpenseCat || !activeHospitalId} icon={<Plus className="w-3.5 h-3.5" />}>
                  {submittingExpenseCat ? 'Saving...' : editingExpenseCat ? 'Update' : 'Add'}
                </Button>
                {editingExpenseCat && (
                  <Button type="button" size="sm" variant="outline" onClick={() => { setEditingExpenseCat(null); setExpCatName(''); }}>
                    Cancel
                  </Button>
                )}
              </div>
            </form>
            {loading ? (
              <div className="p-6 text-center text-[12px] text-[#77778b]">Loading expense categories...</div>
            ) : expenseCategories.length === 0 ? (
              <div className="p-6 text-center text-[12px] text-[#77778b]">No expense categories created yet.</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead>
                    <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                      <th className="py-2 px-4">Name</th>
                      <th className="py-2 px-4 text-right">Edit</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eae8f1]">
                    {expenseCategories.map((cat) => (
                      <tr key={cat.id}>
                        <td className="py-2 px-4 font-medium text-[#202033]">{cat.name}</td>
                        <td className="py-2 px-4 text-right">
                          <Button
                            size="sm"
                            variant="outline"
                            icon={<Pencil className="w-3 h-3" />}
                            onClick={() => {
                              setEditingExpenseCat(cat);
                              setExpCatName(cat.name);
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
        </div>

        {/* Phase 3: Expense Management */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-[13px] text-[#202033]">
              <Receipt className="w-4 h-4 text-[#6d4aff]" />
              <span>Expense Management ({filteredExpenses.length} / {expenses.length})</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2 top-2" />
                <input
                  value={expenseSearch}
                  onChange={(e) => setExpenseSearch(e.target.value)}
                  placeholder="Search description, category..."
                  aria-label="Search expenses"
                  className="w-48 h-[30px] pl-7 pr-2 rounded-[7px] border border-[#dad7e8] text-[11px]"
                />
              </div>
              <select
                value={expenseStatusFilter}
                onChange={(e) => setExpenseStatusFilter(e.target.value)}
                aria-label="Filter expenses by status"
                className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
              >
                <option value="">All Statuses</option>
                <option value="draft">Draft</option>
                <option value="pending_approval">Pending Approval</option>
                <option value="approved">Approved</option>
                <option value="paid">Paid</option>
                <option value="rejected">Rejected</option>
              </select>
              <select
                value={expenseCategoryFilter}
                onChange={(e) => setExpenseCategoryFilter(e.target.value)}
                aria-label="Filter expenses by category"
                className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
              >
                <option value="">All Categories</option>
                {expenseCategories.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </div>
          </div>

          <form onSubmit={handleSaveExpense} className="p-4 bg-[#f8f7fb] border-b border-[#eae8f1] grid grid-cols-1 sm:grid-cols-6 gap-2 items-end">
            <div>
              <label htmlFor="exp-cat" className="block text-[10px] font-semibold text-[#77778b] mb-1">Category *</label>
              <select id="exp-cat" required value={expCategoryId} onChange={(e) => setExpCategoryId(e.target.value)} className="w-full h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">Select Category...</option>
                {expenseCategories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="exp-acct" className="block text-[10px] font-semibold text-[#77778b] mb-1">Account *</label>
              <select id="exp-acct" required value={expAccountId} onChange={(e) => setExpAccountId(e.target.value)} className="w-full h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">Select Account...</option>
                {accounts.filter((a) => a.is_active).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="exp-amt" className="block text-[10px] font-semibold text-[#77778b] mb-1">Amount *</label>
              <input id="exp-amt" type="number" step="0.01" min="0.01" required value={expAmount} onChange={(e) => setExpAmount(e.target.value)} placeholder="0.00" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
            </div>
            <div>
              <label htmlFor="exp-date" className="block text-[10px] font-semibold text-[#77778b] mb-1">Date *</label>
              <input id="exp-date" type="date" required value={expDate} onChange={(e) => setExpDate(e.target.value)} className="w-full h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
            </div>
            <div>
              <label htmlFor="exp-desc" className="block text-[10px] font-semibold text-[#77778b] mb-1">Description *</label>
              <input id="exp-desc" required value={expDescription} onChange={(e) => setExpDescription(e.target.value)} placeholder="Reagent purchase" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
            </div>
            <div className="flex gap-1.5 items-center">
              {!editingExpense && (
                <select aria-label="Initial expense status" value={expInitialStatus} onChange={(e) => setExpInitialStatus(e.target.value as 'draft' | 'pending_approval')} className="h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[11px]">
                  <option value="draft">Draft</option>
                  <option value="pending_approval">Pending</option>
                </select>
              )}
              <Button type="submit" size="sm" disabled={submittingExpense || !activeHospitalId || !expCategoryId || !expAccountId} icon={<Plus className="w-3.5 h-3.5" />}>
                {submittingExpense ? 'Saving...' : editingExpense ? 'Update' : 'Add'}
              </Button>
              {editingExpense && (
                <Button type="button" size="sm" variant="outline" onClick={resetExpenseForm}>Cancel</Button>
              )}
            </div>
          </form>

          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading expenses...</div>
          ) : filteredExpenses.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">
              {expenses.length === 0 ? 'No expenses recorded yet.' : 'No expenses match the current filters.'}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2 px-4">Date</th>
                    <th className="py-2 px-4">Category</th>
                    <th className="py-2 px-4">Account</th>
                    <th className="py-2 px-4">Description</th>
                    <th className="py-2 px-4">Amount</th>
                    <th className="py-2 px-4">Status</th>
                    <th className="py-2 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {filteredExpenses.map((exp) => {
                    const isBusy = transitioningExpenseId === exp.id;
                    const isEditable = exp.status === 'draft' || exp.status === 'pending_approval';
                    return (
                      <tr key={exp.id}>
                        <td className="py-2 px-4 whitespace-nowrap">{exp.expense_date}</td>
                        <td className="py-2 px-4 font-medium">{exp.expense_category_name}</td>
                        <td className="py-2 px-4">{exp.account_name}</td>
                        <td className="py-2 px-4 max-w-xs">{exp.description}</td>
                        <td className="py-2 px-4 font-semibold">{exp.amount}</td>
                        <td className="py-2 px-4">
                          <Badge variant={exp.status === 'paid' ? 'active' : exp.status === 'rejected' ? 'suspended' : exp.status === 'approved' || exp.status === 'pending_approval' ? 'pending' : 'neutral'}>
                            {exp.status}
                          </Badge>
                        </td>
                        <td className="py-2 px-4 text-right">
                          <div className="flex flex-wrap justify-end gap-1.5">
                            <Button size="sm" variant="outline" icon={<Eye className="w-3 h-3" />} onClick={() => void loadExpenseDetail(exp.id)}>
                              Details
                            </Button>
                            {isEditable && (
                              <Button
                                size="sm"
                                variant="outline"
                                icon={<Pencil className="w-3 h-3" />}
                                onClick={() => {
                                  setEditingExpense(exp);
                                  setExpCategoryId(exp.expense_category_id);
                                  setExpAccountId(exp.account_id);
                                  setExpAmount(exp.amount);
                                  setExpDate(exp.expense_date);
                                  setExpDescription(exp.description);
                                }}
                              >
                                Edit
                              </Button>
                            )}
                            {exp.status === 'draft' && (
                              <Button size="sm" variant="outline" disabled={isBusy} onClick={() => void handleTransitionExpenseStatus(exp.id, 'pending_approval')}>
                                Submit
                              </Button>
                            )}
                            {exp.status === 'pending_approval' && (
                              <Button size="sm" variant="secondary" disabled={isBusy} onClick={() => void handleTransitionExpenseStatus(exp.id, 'approved')}>
                                Approve
                              </Button>
                            )}
                            {exp.status === 'approved' && (
                              <Button size="sm" variant="primary" disabled={isBusy} onClick={() => void handleTransitionExpenseStatus(exp.id, 'paid')}>
                                Mark Paid
                              </Button>
                            )}
                            {(exp.status === 'draft' || exp.status === 'pending_approval' || exp.status === 'approved') && (
                              <Button size="sm" variant="outline" disabled={isBusy} onClick={() => void handleTransitionExpenseStatus(exp.id, 'rejected')}>
                                Reject
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {(selectedExpenseDetail || expenseDetailLoading || expenseDetailError) && (
            <div className="m-4 p-4 rounded-[10px] bg-[#f8f7fb] border border-[#eae8f1] space-y-2 text-[12px]">
              <div className="flex items-center justify-between">
                <span className="font-bold text-[#202033]">Expense Details</span>
                <div className="flex gap-2">
                  {selectedExpenseDetail && (
                    <Button size="sm" variant="outline" icon={<RefreshCw className="w-3 h-3" />} onClick={() => void loadExpenseDetail(selectedExpenseDetail.id)}>
                      Refresh
                    </Button>
                  )}
                  <Button size="sm" variant="outline" onClick={() => { setSelectedExpenseDetail(null); setExpenseDetailError(null); }}>
                    Close
                  </Button>
                </div>
              </div>
              {expenseDetailError && (
                <div className="p-2 rounded-[6px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] flex items-center justify-between">
                  <span>{expenseDetailError}</span>
                  {selectedExpenseDetail && (
                    <Button size="sm" variant="outline" onClick={() => void loadExpenseDetail(selectedExpenseDetail.id)}>Retry</Button>
                  )}
                </div>
              )}
              {expenseDetailLoading ? (
                <div className="text-[#77778b]">Loading expense details...</div>
              ) : selectedExpenseDetail ? (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-white rounded-[8px] p-3 border border-[#eae8f1]">
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Category</span><strong>{selectedExpenseDetail.expense_category_name}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Account</span><strong>{selectedExpenseDetail.account_name}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Amount</span><strong>{selectedExpenseDetail.amount}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Date</span><strong>{selectedExpenseDetail.expense_date}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Status</span><strong>{selectedExpenseDetail.status}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Ledger Posted</span><strong>{selectedExpenseDetail.has_ledger_transaction ? 'Yes (EXPENSE)' : 'No'}</strong></div>
                  <div className="col-span-2"><span className="text-[10px] text-[#77778b] uppercase block">Description</span><span>{selectedExpenseDetail.description}</span></div>
                </div>
              ) : null}
            </div>
          )}
        </div>

        {/* Phase 4: Transaction Ledger (Strictly Read-Only) */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-[13px] text-[#202033]">
              <BookOpen className="w-4 h-4 text-[#6d4aff]" />
              <span>Transaction Ledger ({txTotalCount})</span>
              <Badge variant="neutral">Append-Only · Read-Only</Badge>
            </div>
            <Button size="sm" variant="outline" icon={<RefreshCw className="w-3 h-3" />} onClick={() => void loadTransactions()}>
              Refresh Ledger
            </Button>
          </div>

          <div className="p-3 bg-[#f8f7fb] border-b border-[#eae8f1] flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2 top-2" />
              <input
                value={txSearchInput}
                onChange={(e) => setTxSearchInput(e.target.value)}
                placeholder="Search description, invoice #, ref..."
                aria-label="Search ledger transactions"
                className="w-52 h-[30px] pl-7 pr-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
              />
            </div>
            <select
              value={txTypeInput}
              onChange={(e) => setTxTypeInput(e.target.value)}
              aria-label="Filter ledger by transaction type"
              className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
            >
              <option value="">All Types</option>
              <option value="income">Income</option>
              <option value="expense">Expense</option>
              <option value="refund">Refund</option>
              <option value="reversal">Reversal</option>
            </select>
            <select
              value={txAccountInput}
              onChange={(e) => setTxAccountInput(e.target.value)}
              aria-label="Filter ledger by account"
              className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
            >
              <option value="">All Accounts</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>{a.name}</option>
              ))}
            </select>
            <input
              type="date"
              aria-label="Ledger date from"
              value={txDateFromInput}
              onChange={(e) => setTxDateFromInput(e.target.value)}
              className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
            />
            <input
              type="date"
              aria-label="Ledger date to"
              value={txDateToInput}
              onChange={(e) => setTxDateToInput(e.target.value)}
              className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
            />
            <Button
              size="sm"
              onClick={() => {
                setTxPage(1);
                setAppliedTxFilters({
                  search: txSearchInput.trim(),
                  transaction_type: txTypeInput,
                  account_id: txAccountInput,
                  date_from: txDateFromInput,
                  date_to: txDateToInput,
                });
              }}
            >
              Apply
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setTxSearchInput('');
                setTxTypeInput('');
                setTxAccountInput('');
                setTxDateFromInput('');
                setTxDateToInput('');
                setTxPage(1);
                setAppliedTxFilters({ search: '', transaction_type: '', account_id: '', date_from: '', date_to: '' });
              }}
            >
              Clear
            </Button>
          </div>

          {txError && (
            <div className="m-3 p-2.5 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px] flex items-center justify-between">
              <span>{txError}</span>
              <Button size="sm" variant="outline" onClick={() => void loadTransactions()}>Retry</Button>
            </div>
          )}

          {txLoading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading ledger transactions...</div>
          ) : transactions.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No ledger transactions found.</div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead>
                    <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                      <th className="py-2 px-4">Date</th>
                      <th className="py-2 px-4">Type</th>
                      <th className="py-2 px-4">Account</th>
                      <th className="py-2 px-4">Reference</th>
                      <th className="py-2 px-4">Description</th>
                      <th className="py-2 px-4">Amount</th>
                      <th className="py-2 px-4 text-right">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eae8f1]">
                    {transactions.map((tx) => (
                      <tr key={tx.id}>
                        <td className="py-2 px-4 whitespace-nowrap">{tx.transaction_date}</td>
                        <td className="py-2 px-4">
                          <Badge variant={tx.transaction_type === 'income' ? 'active' : tx.transaction_type === 'expense' ? 'pending' : 'neutral'}>
                            {tx.transaction_type}
                          </Badge>
                        </td>
                        <td className="py-2 px-4">{tx.account_name}</td>
                        <td className="py-2 px-4 font-mono text-[11px] text-[#55556b]">
                          {tx.invoice_number ? `Inv ${tx.invoice_number}` : tx.expense_id ? `Exp ${tx.expense_id.slice(0, 8)}` : '—'}
                        </td>
                        <td className="py-2 px-4 max-w-xs">{tx.description}</td>
                        <td className="py-2 px-4 font-semibold">{tx.amount}</td>
                        <td className="py-2 px-4 text-right">
                          <Button size="sm" variant="outline" icon={<Eye className="w-3 h-3" />} onClick={() => void loadTransactionDetail(tx.id)}>
                            Details
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="px-4 py-2.5 border-t border-[#eae8f1] flex items-center justify-between text-[11px] text-[#55556b]">
                <span>Page {txPage} of {Math.max(1, Math.ceil(txTotalCount / 25))}</span>
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" disabled={txPage <= 1 || txLoading} onClick={() => setTxPage((p) => Math.max(1, p - 1))}>
                    Previous
                  </Button>
                  <Button size="sm" variant="outline" disabled={txPage * 25 >= txTotalCount || txLoading} onClick={() => setTxPage((p) => p + 1)}>
                    Next
                  </Button>
                </div>
              </div>
            </>
          )}

          {(selectedTxDetail || txDetailLoading || txDetailError) && (
            <div className="m-4 p-4 rounded-[10px] bg-[#f8f7fb] border border-[#eae8f1] space-y-2 text-[12px]">
              <div className="flex items-center justify-between">
                <span className="font-bold text-[#202033]">Transaction Ledger Details</span>
                <div className="flex gap-2">
                  {selectedTxDetail && (
                    <Button size="sm" variant="outline" icon={<RefreshCw className="w-3 h-3" />} onClick={() => void loadTransactionDetail(selectedTxDetail.id)}>
                      Refresh
                    </Button>
                  )}
                  <Button size="sm" variant="outline" onClick={() => { setSelectedTxDetail(null); setTxDetailError(null); }}>
                    Close
                  </Button>
                </div>
              </div>
              {txDetailError && (
                <div className="p-2 rounded-[6px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] flex items-center justify-between">
                  <span>{txDetailError}</span>
                  {selectedTxDetail && (
                    <Button size="sm" variant="outline" onClick={() => void loadTransactionDetail(selectedTxDetail.id)}>Retry</Button>
                  )}
                </div>
              )}
              {txDetailLoading ? (
                <div className="text-[#77778b]">Loading transaction details...</div>
              ) : selectedTxDetail ? (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-white rounded-[8px] p-3 border border-[#eae8f1]">
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Type</span><strong className="uppercase">{selectedTxDetail.transaction_type}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Amount</span><strong>{selectedTxDetail.amount}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Date</span><strong>{selectedTxDetail.transaction_date}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Account</span><strong>{selectedTxDetail.account_name}</strong></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Category</span><span>{selectedTxDetail.income_category_name || selectedTxDetail.expense_category_name || '—'}</span></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Invoice Ref</span><span className="font-mono">{selectedTxDetail.invoice_number || '—'}</span></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Expense Ref</span><span className="font-mono">{selectedTxDetail.expense_id || '—'}</span></div>
                  <div><span className="text-[10px] text-[#77778b] uppercase block">Description</span><span>{selectedTxDetail.description}</span></div>
                </div>
              ) : null}
            </div>
          )}
        </div>
      </div>
    </DashboardLayout>
  );
};
