import React from 'react';

export type BadgeVariant = 'active' | 'inactive' | 'pending' | 'suspended' | 'neutral';

interface BadgeProps {
  children: React.ReactNode;
  variant?: BadgeVariant;
  className?: string;
}

export const Badge: React.FC<BadgeProps> = ({
  children,
  variant = 'neutral',
  className = '',
}) => {
  const variantStyles: Record<BadgeVariant, string> = {
    active: 'text-[#159b72] bg-[#eefaf6] border border-[#cdeee3]',
    inactive: 'text-[#b45309] bg-[#fef7e6] border border-[#fde6b8]',
    pending: 'text-[#d95766] bg-[#fdf2f3] border border-[#f8d7da]',
    suspended: 'text-[#d95766] bg-[#fdf2f3] border border-[#f8d7da]',
    neutral: 'text-[#202033] bg-[#f8f7fb] border border-[#eae8f1]',
  };

  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-[6px] text-[10px] font-semibold leading-tight ${variantStyles[variant]} ${className}`}
    >
      {children}
    </span>
  );
};
