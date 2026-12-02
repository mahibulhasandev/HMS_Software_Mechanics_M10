import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Building2, Plus, RefreshCw } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { HospitalStatusBadge } from '../../components/hospitals/HospitalStatusBadge';
import { useAuth } from '../../context/AuthContext';
import { hospitalService } from '../../services/hospitalService';
import { Hospital } from '../../types';

export const PlatformDashboard: React.FC = () => {
  const { navItems, sidebarUserProfile } = useAuth();
  const [hospitals, setHospitals] = useState<Hospital[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadHospitals = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await hospitalService.listHospitals({ page_size: 50, ordering: '-created_at' });
      setHospitals(res.results);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load platform hospitals.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHospitals();
  }, [loadHospitals]);

  const stats = useMemo(() => {
    const active = hospitals.filter((h) => h.status === 'active').length;
    const suspended = hospitals.filter((h) => h.status === 'suspended').length;
    return {
      total: hospitals.length,
      active,
      suspended,
    };
  }, [hospitals]);

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Platform Overview"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-[#202033] text-[20px] font-bold leading-tight">
              Platform Hospital Registry
            </h2>
            <p className="text-[#77778b] text-[11px]">
              Live PostgreSQL summary of registered hospital tenants.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              icon={<RefreshCw className="w-3.5 h-3.5" />}
              onClick={() => void loadHospitals()}
              disabled={loading}
            >
              Refresh
            </Button>
            <Link to="/platform/hospitals/new">
              <Button variant="primary" icon={<Plus className="w-3.5 h-3.5" />}>
                Register Hospital
              </Button>
            </Link>
          </div>
        </div>

        {/* Live Metric Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <p className="text-[11px] font-medium text-[#77778b]">Total Hospitals</p>
            <p className="text-[24px] font-bold text-[#202033] mt-1">
              {loading ? '—' : stats.total}
            </p>
          </div>
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <p className="text-[11px] font-medium text-[#77778b]">Active Hospitals</p>
            <p className="text-[24px] font-bold text-[#159b72] mt-1">
              {loading ? '—' : stats.active}
            </p>
          </div>
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 shadow-sm">
            <p className="text-[11px] font-medium text-[#77778b]">Suspended Hospitals</p>
            <p className="text-[24px] font-bold text-[#d95766] mt-1">
              {loading ? '—' : stats.suspended}
            </p>
          </div>
        </div>

        {/* Live Hospitals Table */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-5 py-3.5 border-b border-[#eae8f1] flex items-center justify-between">
            <div className="flex items-center gap-2 text-[13px] font-bold text-[#202033]">
              <Building2 className="w-4 h-4 text-[#6d4aff]" />
              <span>Registered Hospitals</span>
            </div>
            <Link to="/platform/hospitals" className="text-[11px] font-semibold text-[#6d4aff] hover:underline">
              View All
            </Link>
          </div>

          {loading ? (
            <div className="p-8 text-center text-[12px] text-[#77778b]">Loading hospitals...</div>
          ) : error ? (
            <div className="p-8 text-center text-[12px] text-[#d95766]">{error}</div>
          ) : hospitals.length === 0 ? (
            <div className="p-8 text-center text-[12px] text-[#77778b]">
              No hospitals registered in PostgreSQL yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase tracking-wider text-[#77778b]">
                    <th className="py-3 px-4">Hospital</th>
                    <th className="py-3 px-4">Reg. Number</th>
                    <th className="py-3 px-4">Contact</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4 text-right">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {hospitals.map((h) => (
                    <tr key={h.id} className="hover:bg-[#faf9fd]">
                      <td className="py-3 px-4 font-semibold text-[#202033]">{h.name}</td>
                      <td className="py-3 px-4 font-mono text-[11px] text-[#77778b]">
                        {h.registration_number || '—'}
                      </td>
                      <td className="py-3 px-4 text-[#77778b]">
                        {h.email || h.phone || '—'}
                      </td>
                      <td className="py-3 px-4">
                        <HospitalStatusBadge status={h.status} />
                      </td>
                      <td className="py-3 px-4 text-right">
                        <Link
                          to={`/platform/hospitals/${h.id}`}
                          className="text-[11px] font-semibold text-[#6d4aff] hover:underline"
                        >
                          Manage
                        </Link>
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
