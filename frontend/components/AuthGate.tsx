import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Sparkles, Lock, Loader2, AlertTriangle, ArrowRight } from 'lucide-react';

type GateState = 'checking' | 'unreachable' | 'locked' | 'open';

/**
 * One shared password for the whole site.
 * - Asks the server whether a password is needed (/api/auth/status). If APP_PASSWORD is
 *   not set on the server, nothing is shown and the app works as before.
 * - If a request later comes back 401 (session expired, password changed), the lock screen
 *   returns on top of the app. The app stays mounted underneath, so nothing in progress is lost.
 */
export const AuthGate: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [state, setState] = useState<GateState>('checking');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const stateRef = useRef<GateState>('checking');
  stateRef.current = state;

  const checkStatus = useCallback(async () => {
    setState('checking');
    try {
      const res = await fetch('/api/auth/status');
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      setState(data.authRequired && !data.authenticated ? 'locked' : 'open');
    } catch {
      setState('unreachable');
    }
  }, []);

  useEffect(() => {
    checkStatus();
  }, [checkStatus]);

  // Show the lock screen again when any API call is rejected with 401.
  useEffect(() => {
    const originalFetch = window.fetch;
    window.fetch = async (...args: Parameters<typeof fetch>) => {
      const response = await originalFetch(...args);
      const url = typeof args[0] === 'string' ? args[0] : args[0] instanceof URL ? args[0].pathname : args[0].url;
      if (response.status === 401 && url.includes('/api/') && !url.includes('/api/auth/') && stateRef.current === 'open') {
        setError('Your session ended. Please enter the password again.');
        setState('locked');
      }
      return response;
    };
    return () => {
      window.fetch = originalFetch;
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password || isSubmitting) return;
    setIsSubmitting(true);
    setError(null);
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        setError(data.error || `Could not sign in (${res.status})`);
        return;
      }
      setPassword('');
      setState('open');
    } catch {
      setError('Could not reach the server. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const screen = (content: React.ReactNode) => (
    <div className="fixed inset-0 z-[100] bg-slate-50 flex items-center justify-center p-6">
      <div className="w-full max-w-sm bg-white border border-slate-200 rounded-2xl shadow-xl p-8 text-center">
        <div className="w-12 h-12 mx-auto mb-5 rounded-2xl bg-indigo-600 text-white flex items-center justify-center shadow-lg shadow-indigo-500/30">
          <Sparkles size={22} />
        </div>
        <h1 className="text-xl font-bold text-slate-900">Media Strategix</h1>
        {content}
      </div>
    </div>
  );

  if (state === 'checking') {
    return screen(
      <div className="mt-6 flex justify-center text-indigo-600">
        <Loader2 size={24} className="animate-spin" />
      </div>
    );
  }

  if (state === 'unreachable') {
    return screen(
      <>
        <p className="text-sm text-slate-500 mt-2">Could not reach the server.</p>
        <button
          type="button"
          onClick={checkStatus}
          className="mt-6 w-full px-4 py-2.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-semibold transition-colors"
        >
          Try again
        </button>
      </>
    );
  }

  return (
    <>
      {children}
      {state === 'locked' &&
        screen(
          <form onSubmit={handleSubmit}>
            <p className="text-sm text-slate-500 mt-2 mb-6">Enter the password to continue.</p>
            <div className="relative">
              <Lock size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="password"
                autoFocus
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Password"
                className="w-full pl-10 pr-4 py-2.5 bg-white border border-slate-200 rounded-lg text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-200 focus:border-indigo-400"
              />
            </div>
            {error && (
              <div className="mt-3 p-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-xs flex items-start gap-2 text-left">
                <AlertTriangle size={14} className="shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}
            <button
              type="submit"
              disabled={!password || isSubmitting}
              className="mt-4 w-full px-4 py-2.5 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white rounded-lg text-sm font-semibold shadow-md flex items-center justify-center gap-2 transition-colors"
            >
              {isSubmitting ? <Loader2 size={16} className="animate-spin" /> : <ArrowRight size={16} />}
              {isSubmitting ? 'Checking...' : 'Unlock'}
            </button>
          </form>
        )}
    </>
  );
};
