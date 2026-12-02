import React from 'react';
import { ChartMonthData } from '../../types';

interface ActivityOverviewChartProps {
  title: string;
  subtitle: string;
  data: ChartMonthData[];
}

export const ActivityOverviewChart: React.FC<ActivityOverviewChartProps> = ({
  title,
  subtitle,
  data,
}) => {
  return (
    <div className="bg-white border border-[#eae8f1] rounded-[12px] p-[17px] pb-[15px] flex flex-col gap-[10px] w-full min-h-[250px]">
      <div>
        <p className="text-[#202033] text-[13px] font-semibold leading-tight">
          {title}
        </p>
        <p className="text-[#77778b] text-[10px] font-normal leading-tight mt-1">
          {subtitle}
        </p>
      </div>

      {/* Bar Chart Graphics */}
      <div className="flex h-[132px] items-end justify-between pt-[5px] w-full mt-auto px-1">
        {data.map((item, index) => (
          <div
            key={item.month + index}
            className="group relative flex flex-col items-center"
          >
            {/* Hover Tooltip */}
            <div className="absolute -top-7 opacity-0 group-hover:opacity-100 transition-opacity bg-[#202033] text-white text-[9px] px-1.5 py-0.5 rounded shadow pointer-events-none whitespace-nowrap z-10">
              {item.month}: {item.heightPx * 2}
            </div>

            <div
              style={{ height: `${item.heightPx}px` }}
              className={`w-[19px] rounded-t-[4px] transition-all duration-300 hover:brightness-95 cursor-pointer ${
                item.isHighlighted ? 'bg-[#6d4aff]' : 'bg-[#dcd4ff]'
              }`}
            />
          </div>
        ))}
      </div>

      {/* Month Labels */}
      <div className="flex items-start justify-between text-[#77778b] text-[8px] font-normal w-full px-1">
        {data.map((item) => (
          <span key={item.month} className="w-[19px] text-center">
            {item.month}
          </span>
        ))}
      </div>
    </div>
  );
};
