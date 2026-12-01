import React from 'react';
import { ActivityItem } from '../../types';

interface RecentActivityListProps {
  activities: ActivityItem[];
  title?: string;
}

export const RecentActivityList: React.FC<RecentActivityListProps> = ({
  activities,
  title = 'Recent Activity',
}) => {
  return (
    <div className="bg-white border border-[#eae8f1] rounded-[12px] p-[17px] pb-[15px] flex flex-col gap-[10px] w-full min-h-[250px]">
      <p className="text-[#202033] text-[13px] font-semibold leading-tight">
        {title}
      </p>

      <div className="flex flex-col w-full">
        {activities.map((activity, index) => (
          <div
            key={activity.id || index}
            className={`flex items-center gap-[9px] py-[7px] ${
              index !== activities.length - 1 ? 'border-b border-[#eae8f1]' : ''
            }`}
          >
            {/* 7px Activity Indicator Dot */}
            <div
              className={`w-[7px] h-[7px] rounded-full shrink-0 ${
                activity.isRecent ? 'bg-[#6d4aff]' : 'bg-[#b9b5c9]'
              }`}
            />

            {/* Activity Content */}
            <div className="flex flex-col gap-[2px] flex-1 min-w-0">
              <p className="text-[#202033] text-[10px] font-medium truncate leading-tight">
                {activity.title}
              </p>
              <p className="text-[#77778b] text-[9px] font-normal truncate leading-tight">
                {activity.subtitle}
              </p>
            </div>

            {/* Timestamp */}
            <p className="text-[#77778b] text-[8px] font-normal shrink-0">
              {activity.time}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
};
