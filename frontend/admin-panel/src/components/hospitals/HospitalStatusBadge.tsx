import React from 'react';
import { HospitalStatus } from '../../types';
import { Badge, BadgeVariant } from '../common/Badge';

interface HospitalStatusBadgeProps {
  status: HospitalStatus;
  className?: string;
}

const STATUS_META: Record<HospitalStatus, { label: string; variant: BadgeVariant }> = {
  active: { label: 'Active', variant: 'active' },
  inactive: { label: 'Inactive', variant: 'inactive' },
  suspended: { label: 'Suspended', variant: 'suspended' },
};

export const HospitalStatusBadge: React.FC<HospitalStatusBadgeProps> = ({
  status,
  className,
}) => {
  const meta = STATUS_META[status] ?? { label: status, variant: 'neutral' };
  return (
    <Badge variant={meta.variant} className={className}>
      {meta.label}
    </Badge>
  );
};
