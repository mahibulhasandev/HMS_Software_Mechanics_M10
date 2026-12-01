import React from 'react';
import { HospitalRecord, AppointmentRecord } from '../../types';

interface HospitalTableProps {
  type: 'hospitals';
  title: string;
  data: HospitalRecord[];
}

interface AppointmentTableProps {
  type: 'appointments';
  title: string;
  data: AppointmentRecord[];
}

type RecentRecordsTableProps = HospitalTableProps | AppointmentTableProps;

export const RecentRecordsTable: React.FC<RecentRecordsTableProps> = (props) => {
  const { title } = props;

  return (
    <div className="bg-white border border-[#eae8f1] rounded-[12px] p-[17px] pb-[15px] flex flex-col gap-[10px] w-full min-h-[220px]">
      <p className="text-[#202033] text-[13px] font-semibold leading-tight">
        {title}
      </p>

      {/* Table Header */}
      <div className="bg-[#f8f7fb] rounded-[6px] px-[8px] py-[9px] flex items-center justify-between text-[#77778b] text-[9px] font-semibold">
        {props.type === 'hospitals' ? (
          <>
            <span className="w-1/2 text-left">HOSPITAL</span>
            <span className="w-1/4 text-center">STATUS</span>
            <span className="w-1/4 text-right">PLAN</span>
          </>
        ) : (
          <>
            <span className="w-1/2 text-left">PATIENT</span>
            <span className="w-1/4 text-center">DOCTOR</span>
            <span className="w-1/4 text-right">TIME</span>
          </>
        )}
      </div>

      {/* Table Body */}
      <div className="flex flex-col w-full">
        {props.type === 'hospitals' ? (
          props.data.map((record, index) => (
            <div
              key={record.id || index}
              className={`flex items-center justify-between py-[10px] text-[9px] font-medium ${
                index !== props.data.length - 1 ? 'border-b border-[#eae8f1]' : ''
              }`}
            >
              <span className="w-1/2 text-left text-[#202033] truncate">
                {record.hospital}
              </span>
              <span
                className={`w-1/4 text-center truncate ${
                  record.status === 'Pending' ? 'text-[#d95766]' : 'text-[#202033]'
                }`}
              >
                {record.status}
              </span>
              <span className="w-1/4 text-right text-[#202033] truncate">
                {record.plan}
              </span>
            </div>
          ))
        ) : (
          props.data.map((record, index) => (
            <div
              key={record.id || index}
              className={`flex items-center justify-between py-[10px] text-[9px] font-medium ${
                index !== props.data.length - 1 ? 'border-b border-[#eae8f1]' : ''
              }`}
            >
              <span className="w-1/2 text-left text-[#202033] truncate">
                {record.patient}
              </span>
              <span className="w-1/4 text-center text-[#202033] truncate">
                {record.doctor}
              </span>
              <span className="w-1/4 text-right text-[#202033] truncate">
                {record.time}
              </span>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
