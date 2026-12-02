import React, { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { AlertCircle, Eye, EyeOff, Lock, Mail } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { AuthServiceError } from '../../services/authService';
import { Button } from '../../components/common/Button';

export const LoginPage: React.FC = () => {
  const { login, isAuthenticated, isLoading, defaultRoute } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isNetworkError, setIsNetworkError] = useState(false);

  const fromState = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname;

  useEffect(() => {
    if (!isLoading && isAuthenticated) {
      const target = fromState && fromState !== '/login' ? fromState : defaultRoute;
      navigate(target, { replace: true });
    }
  }, [isAuthenticated, isLoading, defaultRoute, fromState, navigate]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedIdentifier = identifier.trim();

    if (!trimmedIdentifier || !password) {
      setErrorMessage('Please enter both your email/phone and password.');
      setIsNetworkError(false);
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);
    setIsNetworkError(false);

    try {
      await login(trimmedIdentifier, password);
    } catch (err) {
      if (err instanceof AuthServiceError) {
        setErrorMessage(err.message);
        setIsNetworkError(err.isNetworkError);
      } else {
        setErrorMessage('An unexpected error occurred during sign in.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#f6f5fa] flex flex-col justify-center items-center px-4 py-10">
      <div className="w-full max-w-[420px] bg-white border border-[#eae8f1] rounded-[14px] shadow-sm p-7 sm:p-8">
        {/* Brand Header */}
        <div className="flex items-center gap-3 mb-6">
          <div className="w-[42px] h-[42px] rounded-full bg-[#6d4aff] flex items-center justify-center shrink-0 shadow-sm">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M12 5V19M5 12H19" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </div>
          <div>
            <h1 className="font-bold text-[#202033] text-[20px] leading-tight">
              HMS Software Mechanics
            </h1>
            <p className="text-[#77778b] text-[12px]">
              Sign in with your hospital staff credentials
            </p>
          </div>
        </div>

        {errorMessage && (
          <div
            role="alert"
            className={`mb-5 flex items-start gap-2.5 p-3.5 rounded-[10px] border text-[12.5px] ${
              isNetworkError
                ? 'bg-amber-50 border-amber-200 text-amber-900'
                : 'bg-red-50 border-red-200 text-red-800'
            }`}
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{errorMessage}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <div>
            <label htmlFor="identifier" className="block text-[12px] font-semibold text-[#202033] mb-1.5">
              Email or Phone Number
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-[#77778b] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                id="identifier"
                name="identifier"
                type="text"
                autoComplete="username"
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="doctor@hospital.org or +8801..."
                disabled={submitting}
                className="w-full h-[42px] pl-9 pr-3 rounded-[9px] border border-[#dad7e8] bg-white text-[13px] text-[#202033] placeholder-[#a2a0b0] focus:outline-none focus:ring-2 focus:ring-[#6d4aff]/25 focus:border-[#6d4aff]"
              />
            </div>
          </div>

          <div>
            <label htmlFor="password" className="block text-[12px] font-semibold text-[#202033] mb-1.5">
              Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-[#77778b] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                id="password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                disabled={submitting}
                className="w-full h-[42px] pl-9 pr-10 rounded-[9px] border border-[#dad7e8] bg-white text-[13px] text-[#202033] placeholder-[#a2a0b0] focus:outline-none focus:ring-2 focus:ring-[#6d4aff]/25 focus:border-[#6d4aff]"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-[#77778b] hover:text-[#202033]"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div className="pt-2">
            <Button type="submit" disabled={submitting} className="w-full h-[42px] justify-center text-[13px]">
              {submitting ? 'Signing in...' : 'Sign In'}
            </Button>
          </div>
        </form>
      </div>

      <p className="mt-5 text-[11px] text-[#77778b]">
        Authenticated via Django Session &amp; Tenant Isolation (M10)
      </p>
    </div>
  );
};
