import React from 'react';
import { hospitalService } from '../../services/hospitalService';

export const DemoModeBadge: React.FC = () => {
  if (!hospitalService.isMockMode) {
    return null;
  }

  return (
    <span
      title="Using separated in-memory mock data adapter (VITE_USE_MOCK_HOSPITALS !== 'false')"
      className="inline-flex items-center gap-1.5 text-[10px] font-semibold px-2 py-0.5 rounded-[6px] bg-[#eee9ff] text-[#6d4aff] border border-[#dcd4ff]"
    >
      <span className="w-1.5 h-1.5 rounded-full bg-[#6d4aff]" aria-hidden="true" />
      <span>Demo Data</span>
    </span>
  );
};
