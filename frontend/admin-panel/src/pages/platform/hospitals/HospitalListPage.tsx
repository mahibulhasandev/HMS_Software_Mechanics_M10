import React, { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Eye,
  PauseCircle,
  Pencil,
  Plus,
  RefreshCw,
  Search,
} from 'lucide-react';
import { DashboardLayout } from '../../../components/layout/DashboardLayout';
import { Button } from '../../../components/common/Button';
import { ConfirmDialog } from '../../../components/common/ConfirmDialog';
import { HospitalStatusBadge } from '../../../components/hospitals/HospitalStatusBadge';
import { DemoModeBadge } from '../../../components/hospitals/DemoModeBadge';
import {
  Hospital,
  HospitalOrderingField,
  HospitalStatus,
  PaginatedResponse,
} from '../../../types';
import {
  platformManagementNav,
  platformUserProfile,
  platformWorkspaceNav,
} from '../../../services/mockData';
import { HOSPITAL_STATUS_OPTIONS } from '../../../services/hospitalMockData';
import { HospitalServiceError, hospitalService, isAbortError } from '../../../services/hospitalService';

type PendingStatusAction = {
  hospital: Hospital;
  action: 'activate' | 'suspend';
};

export const HospitalListPage: React.FC = () => {
  const navigate = useNavigate();
  const tableCaptionId = useId();
  const searchInputId = useId();
  const statusSelectId = useId();
  const orderSelectId = useId();

  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<HospitalStatus | ''>('');
  const [ordering, setOrdering] = useState<HospitalOrderingField>('name');
  const [page, setPage] = useState(1);
  const pageSize = 5;

  const [data, setData] = useState<PaginatedResponse<Hospital> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [pendingAction, setPendingAction] = useState<PendingStatusAction | null>(null);
  const [actionLoading, setActionLoading] = useState(false);
  const [toast, setToast] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const abortControllerRef = useRef<AbortController | null>(null);
  const requestSeqRef = useRef(0);

  // Debounce search input (280ms) and clean up timer on unmount/change
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search);
    }, 280);
    return () => window.clearTimeout(timer);
  }, [search]);

  const loadHospitals = useCallback(async () => {
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;
    const seq = ++requestSeqRef.current;

    setLoading(true);
    setError(null);
    try {
      const response = await hospitalService.listHospitals(
        {
          search: debouncedSearch,
          status: statusFilter,
          ordering,
          page,
          page_size: pageSize,
        },
        { signal: controller.signal }
      );
      if (seq !== requestSeqRef.current) return;
      setData(response);
    } catch (err) {
      if (isAbortError(err) || seq !== requestSeqRef.current) return;
      const msg =
        err instanceof HospitalServiceError
          ? err.message
          : 'Unable to load hospitals. Please try again.';
      setError(msg);
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [debouncedSearch, statusFilter, ordering, page]);

  useEffect(() => {
    loadHospitals();
    return () => {
      abortControllerRef.current?.abort();
    };
  }, [loadHospitals]);

  const handleConfirmStatusAction = async () => {
    if (!pendingAction) return;
    setActionLoading(true);
    try {
      const result =
        pendingAction.action === 'activate'
          ? await hospitalService.activateHospital(pendingAction.hospital.id)
          : await hospitalService.suspendHospital(pendingAction.hospital.id);
      setToast({ type: 'success', text: result.message });
      setPendingAction(null);
      await loadHospitals();
    } catch (err) {
      const msg =
        err instanceof HospitalServiceError
          ? err.message
          : 'Unable to update hospital status.';
      setToast({ type: 'error', text: msg });
      setPendingAction(null);
    } finally {
      setActionLoading(false);
    }
  };

  const handleClearFilters = () => {
    setSearch('');
    setDebouncedSearch('');
    setStatusFilter('');
    setOrdering('name');
    setPage(1);
  };

  const hasActiveFilters = Boolean(search.trim() || statusFilter);
  const hospitals = data?.results ?? [];

  return (
    <DashboardLayout
      workspaceNav={platformWorkspaceNav}
      managementNav={platformManagementNav}
      userProfile={platformUserProfile}
      pageTitle="Hospital Management"
    >
      <div className="flex flex-col gap-4 md:gap-5 max-w-[1440px] mx-auto">
        {/* Page Header Row */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-col gap-1">
            <div className="flex items-center gap-2">
              <h2 className="text-[#202033] text-[19px] md:text-[21px] font-bold leading-tight">
                Hospitals Directory
              </h2>
              <DemoModeBadge />
            </div>
            <p className="text-[#77778b] text-[11px] font-normal leading-tight">
              Manage hospital tenants, registration records, and operational status.
            </p>
          </div>

          <Button
            variant="primary"
            size="md"
            icon={<Plus className="w-3.5 h-3.5" aria-hidden="true" />}
            onClick={() => navigate('/platform/hospitals/new')}
            className="self-start sm:self-auto shrink-0"
          >
            Register Hospital
          </Button>
        </div>

        {/* Search & Filters Card */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4">
          <search>
            <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
              {/* Search input */}
              <div className="md:col-span-6 flex flex-col gap-1">
                <label
                  htmlFor={searchInputId}
                  className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider"
                >
                  Search
                </label>
                <div className="relative">
                  <Search
                    className="w-3.5 h-3.5 text-[#77778b] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                    aria-hidden="true"
                  />
                  <input
                    id={searchInputId}
                    type="search"
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(1);
                    }}
                    placeholder="Search by hospital name, registration no, email or phone..."
                    className="w-full rounded-[8px] border border-[#eae8f1] bg-[#f8f7fb] pl-9 pr-3 py-2 text-[12px] text-[#202033] placeholder:text-[#a2a0b0] focus:bg-white focus:border-[#6d4aff] focus:outline-none focus:ring-2 focus:ring-[#6d4aff]/20"
                  />
                </div>
              </div>

              {/* Status filter */}
              <div className="md:col-span-3 flex flex-col gap-1">
                <label
                  htmlFor={statusSelectId}
                  className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider"
                >
                  Status
                </label>
                <select
                  id={statusSelectId}
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value as HospitalStatus | '');
                    setPage(1);
                  }}
                  className="w-full rounded-[8px] border border-[#eae8f1] bg-[#f8f7fb] px-3 py-2 text-[12px] text-[#202033] focus:bg-white focus:border-[#6d4aff] focus:outline-none focus:ring-2 focus:ring-[#6d4aff]/20"
                >
                  <option value="">All Statuses</option>
                  {HOSPITAL_STATUS_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              {/* Ordering */}
              <div className="md:col-span-3 flex flex-col gap-1">
                <label
                  htmlFor={orderSelectId}
                  className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider"
                >
                  Sort By
                </label>
                <select
                  id={orderSelectId}
                  value={ordering}
                  onChange={(e) => {
                    setOrdering(e.target.value as HospitalOrderingField);
                    setPage(1);
                  }}
                  className="w-full rounded-[8px] border border-[#eae8f1] bg-[#f8f7fb] px-3 py-2 text-[12px] text-[#202033] focus:bg-white focus:border-[#6d4aff] focus:outline-none focus:ring-2 focus:ring-[#6d4aff]/20"
                >
                  <option value="name">Name (A–Z)</option>
                  <option value="-name">Name (Z–A)</option>
                  <option value="-created_at">Newest First</option>
                  <option value="created_at">Oldest First</option>
                  <option value="status">Status (A–Z)</option>
                </select>
              </div>
            </div>
          </search>
        </div>

        {/* Table Card */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center justify-between gap-2">
            <h3 id={tableCaptionId} className="text-[13px] font-semibold text-[#202033]">
              Registered Hospitals
              {data && !loading ? ` (${data.count})` : ''}
            </h3>
            {hasActiveFilters && (
              <Button variant="ghost" size="sm" onClick={handleClearFilters}>
                Clear Filters
              </Button>
            )}
          </div>

          {/* Loading State */}
          {loading && (
            <div className="p-6 flex flex-col gap-3" aria-busy="true" aria-label="Loading hospitals">
              {[0, 1, 2, 3, 4].map((idx) => (
                <div
                  key={idx}
                  className="h-12 w-full rounded-[8px] bg-[#f8f7fb] animate-pulse"
                />
              ))}
            </div>
          )}

          {/* Error State */}
          {!loading && error && (
            <div
              role="alert"
              className="p-8 flex flex-col items-center justify-center text-center gap-3"
            >
              <div className="w-10 h-10 rounded-full bg-[#fdf2f3] text-[#d95766] flex items-center justify-center">
                <AlertCircle className="w-5 h-5" aria-hidden="true" />
              </div>
              <p className="text-[13px] font-semibold text-[#202033]">
                Failed to load hospitals
              </p>
              <p className="text-[11px] text-[#77778b] max-w-[360px]">{error}</p>
              <Button
                variant="outline"
                size="sm"
                icon={<RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
                onClick={loadHospitals}
              >
                Retry
              </Button>
            </div>
          )}

          {/* Empty State */}
          {!loading && !error && hospitals.length === 0 && (
            <div className="p-10 flex flex-col items-center justify-center text-center gap-3">
              <div className="w-11 h-11 rounded-full bg-[#eee9ff] text-[#6d4aff] flex items-center justify-center">
                <Building2 className="w-5 h-5" aria-hidden="true" />
              </div>
              <p className="text-[14px] font-semibold text-[#202033]">
                No hospitals found
              </p>
              <p className="text-[11px] text-[#77778b] max-w-[360px]">
                {hasActiveFilters
                  ? 'No hospitals match your current search or status filter.'
                  : 'Get started by registering the first hospital tenant.'}
              </p>
              {hasActiveFilters ? (
                <Button variant="outline" size="sm" onClick={handleClearFilters}>
                  Reset Filters
                </Button>
              ) : (
                <Button
                  variant="primary"
                  size="sm"
                  icon={<Plus className="w-3.5 h-3.5" aria-hidden="true" />}
                  onClick={() => navigate('/platform/hospitals/new')}
                >
                  Register Hospital
                </Button>
              )}
            </div>
          )}

          {/* Data Table */}
          {!loading && !error && hospitals.length > 0 && (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={tableCaptionId}
              className="hms-table-wrapper hms-responsive-table p-3 md:p-0"
            >
              <table>
                <thead>
                  <tr className="bg-[#f8f7fb] text-[#77778b] text-[10px] font-semibold uppercase tracking-wider">
                    <th scope="col" className="text-left px-4 py-3 border-b border-[#eae8f1]">
                      Hospital
                    </th>
                    <th scope="col" className="text-left px-4 py-3 border-b border-[#eae8f1]">
                      Registration No
                    </th>
                    <th scope="col" className="text-left px-4 py-3 border-b border-[#eae8f1]">
                      Contact
                    </th>
                    <th scope="col" className="text-left px-4 py-3 border-b border-[#eae8f1]">
                      Status
                    </th>
                    <th scope="col" className="text-left px-4 py-3 border-b border-[#eae8f1]">
                      Timezone
                    </th>
                    <th scope="col" className="text-right px-4 py-3 border-b border-[#eae8f1]">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1] text-[12px]">
                  {hospitals.map((hospital) => (
                    <tr
                      key={hospital.id}
                      className="hover:bg-[#f8f7fb]/60 transition-colors"
                    >
                      <th scope="row" className="text-left px-4 py-3 font-semibold text-[#202033]">
                        <Link
                          to={`/platform/hospitals/${hospital.id}`}
                          className="hover:text-[#6d4aff] transition-colors block truncate max-w-[240px]"
                        >
                          {hospital.name}
                        </Link>
                      </th>
                      <td data-label="Registration No" className="px-4 py-3 text-[#202033] font-mono text-[11px]">
                        {hospital.registration_number || (
                          <span className="text-[#a2a0b0] font-sans">—</span>
                        )}
                      </td>
                      <td data-label="Contact" className="px-4 py-3">
                        <div className="flex flex-col text-[11px] leading-tight">
                          <span className="text-[#202033]">{hospital.email}</span>
                          <span className="text-[#77778b] text-[10px] mt-0.5">{hospital.phone}</span>
                        </div>
                      </td>
                      <td data-label="Status" className="px-4 py-3">
                        <HospitalStatusBadge status={hospital.status} />
                      </td>
                      <td data-label="Timezone" className="px-4 py-3 text-[#77778b] text-[11px]">
                        {hospital.timezone}
                      </td>
                      <td data-label="Actions" className="px-4 py-3">
                        <div className="flex items-center justify-end gap-1.5 flex-wrap">
                          <Button
                            variant="ghost"
                            size="sm"
                            icon={<Eye className="w-3.5 h-3.5" aria-hidden="true" />}
                            onClick={() => navigate(`/platform/hospitals/${hospital.id}`)}
                            aria-label={`View details for ${hospital.name}`}
                          >
                            View
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            icon={<Pencil className="w-3.5 h-3.5" aria-hidden="true" />}
                            onClick={() => navigate(`/platform/hospitals/${hospital.id}/edit`)}
                            aria-label={`Edit profile for ${hospital.name}`}
                          >
                            Edit
                          </Button>
                          {hospital.status !== 'active' && (
                            <Button
                              variant="secondary"
                              size="sm"
                              icon={<CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />}
                              onClick={() =>
                                setPendingAction({ hospital, action: 'activate' })
                              }
                            >
                              Activate
                            </Button>
                          )}
                          {hospital.status !== 'suspended' && (
                            <Button
                              variant="outline"
                              size="sm"
                              icon={<PauseCircle className="w-3.5 h-3.5 text-[#d95766]" aria-hidden="true" />}
                              onClick={() =>
                                setPendingAction({ hospital, action: 'suspend' })
                              }
                              className="text-[#d95766] hover:bg-[#fdf2f3]"
                            >
                              Suspend
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Pagination Footer */}
          {!loading && !error && data && data.count > 0 && (
            <div className="px-4 py-3 border-t border-[#eae8f1] flex flex-col sm:flex-row items-center justify-between gap-3 text-[11px] text-[#77778b]">
              <span>
                Page <strong className="text-[#202033]">{data.page}</strong> of{' '}
                <strong className="text-[#202033]">{data.total_pages}</strong> · {data.count}{' '}
                total hospitals
              </span>

              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  icon={<ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />}
                  disabled={data.page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={data.page >= data.total_pages}
                  onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                >
                  <span className="mr-1">Next</span>
                  <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Status Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(pendingAction)}
        title={
          pendingAction?.action === 'activate'
            ? 'Activate Hospital?'
            : 'Suspend Hospital?'
        }
        description={
          pendingAction?.action === 'activate'
            ? `Are you sure you want to activate "${pendingAction.hospital.name}"? Its status will transition to Active.`
            : `Are you sure you want to suspend "${pendingAction?.hospital.name}"? Its status will transition to Suspended.`
        }
        confirmLabel={
          pendingAction?.action === 'activate' ? 'Activate Hospital' : 'Suspend Hospital'
        }
        variant={pendingAction?.action === 'suspend' ? 'danger' : 'primary'}
        isLoading={actionLoading}
        onConfirm={handleConfirmStatusAction}
        onCancel={() => setPendingAction(null)}
      />

      {/* Feedback Toast */}
      {toast && (
        <div
          role="status"
          aria-live="polite"
          className={`fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-[8px] shadow-lg text-[12px] flex items-center gap-3 ${
            toast.type === 'error'
              ? 'bg-[#d95766] text-white'
              : 'bg-[#202033] text-white'
          }`}
        >
          <span>{toast.text}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            className="opacity-80 hover:opacity-100"
            aria-label="Dismiss notification"
          >
            ✕
          </button>
        </div>
      )}
    </DashboardLayout>
  );
};
