import React from 'react';
import { QuickActionItem } from '../../types';

interface QuickActionsPanelProps {
  actions: QuickActionItem[];
  onActionClick?: (actionKey: string) => void;
  title?: string;
}

export const QuickActionsPanel: React.FC<QuickActionsPanelProps> = ({
  actions,
  onActionClick,
  title = 'Quick Actions',
}) => {
  return (
    <div className="bg-white border border-[#eae8f1] rounded-[12px] p-[17px] pb-[15px] flex flex-col gap-[10px] w-full min-h-[220px]">
      <p className="text-[#202033] text-[13px] font-semibold leading-tight">
        {title}
      </p>

      <div className="flex flex-col gap-[7px] w-full">
        {actions.map((action) => (
          <button
            key={action.id}
            type="button"
            onClick={() => onActionClick?.(action.actionKey)}
            className={`flex items-center gap-[8px] p-[9px] rounded-[7px] w-full text-left transition-all duration-200 cursor-pointer ${
              action.isPrimary
                ? 'bg-[#eee9ff] hover:bg-[#e4ddff]'
                : 'bg-[#f8f7fb] hover:bg-[#f0eef7]'
            }`}
          >
            <span className="text-[#6d4aff] font-bold text-[12px] shrink-0 leading-none">
              ＋
            </span>
            <span className="text-[#202033] font-medium text-[10px] truncate leading-tight">
              {action.label}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
};
