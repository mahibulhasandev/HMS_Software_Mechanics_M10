import React from 'react';
import { MetricCardData } from '../../types';

interface MetricCardProps {
  metric: MetricCardData;
}

export const MetricCard: React.FC<MetricCardProps> = ({ metric }) => {
  return (
    <div className="bg-white border border-[#eae8f1] rounded-[10px] md:rounded-[12px] px-[13px] py-[10px] md:px-[17px] md:py-[15px] flex items-center md:items-start justify-between md:justify-start md:flex-col gap-[3px] md:gap-[7px] min-h-[70px] md:h-[112px] w-full transition-shadow hover:shadow-card">
      <div className="flex flex-col gap-[3px] md:gap-[7px] items-start">
        <p className="text-[#77778b] text-[10px] md:text-[11px] font-normal leading-tight">
          {metric.label}
        </p>
        <p className="text-[#202033] text-[20px] md:text-[25px] font-bold leading-none tracking-tight">
          {metric.value}
        </p>
      </div>
      <p className="text-[#159b72] text-[9px] md:text-[10px] font-medium leading-tight md:mt-auto">
        {metric.change}
      </p>
    </div>
  );
};
