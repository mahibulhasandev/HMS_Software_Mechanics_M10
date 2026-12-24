import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Building2, Plus, RefreshCw } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';

interface DepartmentRecord {
  id: string;
  name: string;
  code: string;
  department_type: string;
  description: string;
  is_active: boolean;
}

export const HospitalDepartmentsPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId } = useAuth();
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [departmentType, setDepartmentType] = useState('clinical');
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const activeHospitalIdRef = useRef<string | null>(activeHospitalId);
  const loadSeqRef = useRef(0);

  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
    loadSeqRef.current += 1;
    setDepartments([]);
    setName('');
    setCode('');
    setDescription('');
    setError(null);
    setSuccess(null);
  }, [activeHospitalId]);

  const loadDepartments = useCallback(async () => {
    const reqSeq = ++loadSeqRef.current;
    const reqHospitalId = activeHospitalId;
    if (!reqHospitalId) {
      setDepartments([]);
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<DepartmentRecord[] | { results: DepartmentRecord[] }>(
        '/api/departments/',
        { method: 'GET' },
        { hospitalId: reqHospitalId }
      );
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setDepartments(unwrapList(res));
    } catch (err) {
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to load departments.');
    } finally {
      if (reqSeq === loadSeqRef.current && activeHospitalIdRef.current === reqHospitalId) {
        setLoading(false);
      }
    }
  }, [activeHospitalId]);

  useEffect(() => {
    void loadDepartments();
  }, [loadDepartments]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        '/api/departments/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: activeHospitalId,
            name: name.trim(),
            code: code.trim().toUpperCase(),
            department_type: departmentType,
            description: description.trim(),
            is_active: true,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Department ${name} created.`);
      setName('');
      setCode('');
      setDescription('');
      await loadDepartments();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create department.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Hospital Departments"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Hospital Departments</h2>
            <p className="text-[11px] text-[#77778b]">Create and manage clinical and operational departments.</p>
          </div>
          <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadDepartments()}>
            Refresh
          </Button>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        <form onSubmit={handleCreate} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 grid grid-cols-1 sm:grid-cols-5 gap-3 items-end">
          <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Department Name" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
          <input required value={code} onChange={(e) => setCode(e.target.value)} placeholder="Code (e.g. CARD)" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
          <select value={departmentType} onChange={(e) => setDepartmentType(e.target.value)} className="h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
            <option value="clinical">Clinical</option>
            <option value="nursing">Nursing</option>
            <option value="diagnostic">Diagnostic / Laboratory</option>
            <option value="pharmacy">Pharmacy</option>
            <option value="accounting">Accounting &amp; Finance</option>
            <option value="administrative">Administrative &amp; Management</option>
            <option value="support">Support &amp; Maintenance</option>
          </select>
          <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Description" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
          <Button type="submit" disabled={submitting} icon={<Plus className="w-3.5 h-3.5" />}>
            {submitting ? 'Creating...' : 'Create Department'}
          </Button>
        </form>

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px]">
            <Building2 className="w-4 h-4 text-[#6d4aff]" />
            <span>Departments ({departments.length})</span>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading departments...</div>
          ) : departments.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No departments found.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Code</th>
                    <th className="py-2.5 px-4">Name</th>
                    <th className="py-2.5 px-4">Type</th>
                    <th className="py-2.5 px-4">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {departments.map((d) => (
                    <tr key={d.id}>
                      <td className="py-2.5 px-4 font-mono font-semibold">{d.code}</td>
                      <td className="py-2.5 px-4 font-semibold">{d.name}</td>
                      <td className="py-2.5 px-4 uppercase text-[11px]">{d.department_type}</td>
                      <td className="py-2.5 px-4"><Badge variant={d.is_active ? 'active' : 'inactive'}>{d.is_active ? 'active' : 'inactive'}</Badge></td>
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
