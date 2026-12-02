import React from 'react';

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger' | 'outline';
  size?: 'sm' | 'md' | 'lg';
  icon?: React.ReactNode;
}

export const Button: React.FC<ButtonProps> = ({
  children,
  variant = 'primary',
  size = 'md',
  icon,
  className = '',
  type = 'button',
  ...props
}) => {
  const baseStyles =
    'inline-flex items-center justify-center font-semibold rounded-[7px] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[#6d4aff] focus-visible:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed';

  const sizeStyles = {
    sm: 'px-[11px] py-[7px] text-[10px]',
    md: 'px-[13px] py-[10px] text-[11px]',
    lg: 'px-[16px] py-[12px] text-[12px]',
  };

  const variantStyles = {
    primary: 'bg-[#6d4aff] text-white hover:bg-[#5a38e6] active:bg-[#4828cc]',
    secondary: 'bg-[#eee9ff] text-[#6d4aff] hover:bg-[#e2d9ff]',
    ghost: 'bg-transparent text-[#77778b] hover:bg-[#f6f5fa] hover:text-[#202033]',
    danger: 'bg-[#d95766] text-white hover:bg-[#c24453] active:bg-[#a93644]',
    outline: 'bg-white text-[#202033] border border-[#eae8f1] hover:bg-[#f8f7fb]',
  };

  return (
    <button
      type={type}
      className={`${baseStyles} ${sizeStyles[size]} ${variantStyles[variant]} ${className}`}
      {...props}
    >
      {icon && <span className="mr-1.5 inline-flex items-center">{icon}</span>}
      {children}
    </button>
  );
};
