import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Lock, Mail, ShieldCheck, ArrowRight, AlertCircle } from 'lucide-react';
import { apiRequest, setStoredSession } from '../lib/api';
import { TokenResponse } from '../types';

export function LoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState('portaria@cooperativaeducacionalsarom.com');
  const [password, setPassword] = useState('Sarom@2026!');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<TokenResponse>('/api/v1/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      setStoredSession(data.access_token, data.user);
      navigate('/');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha na autenticação.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-ces-greenLight via-white to-ces-amberLight flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-3xl shadow-xl shadow-slate-200/70 border border-slate-100 overflow-hidden">
        <div className="h-2 bg-gradient-to-r from-ces-green via-emerald-500 to-ces-amber" />

        <div className="p-8">
          <div className="flex flex-col items-center text-center">
            <div className="h-20 w-36 flex items-center justify-center mb-3">
              <img
                src="/logo-ces.png"
                alt="CES - Cooperativa Educacional Sarom"
                className="max-h-full max-w-full object-contain"
              />
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-ces-greenLight px-3 py-1 text-xs font-bold text-ces-greenDark">
              <ShieldCheck className="h-3.5 w-3.5 text-ces-green" />
              Controle de Acesso Escolar • LGPD
            </span>
            <h1 className="mt-3 text-2xl font-extrabold text-slate-900">
              Painel da Portaria
            </h1>
            <p className="mt-1 text-sm text-slate-500">
              Cooperativa Educacional Sarom — São Roque de Minas
            </p>
          </div>

          {error && (
            <div className="mt-5 flex items-start gap-2.5 rounded-xl bg-rose-50 border border-rose-200 p-3.5 text-xs font-medium text-rose-800">
              <AlertCircle className="h-4 w-4 shrink-0 text-rose-600 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1.5">
                E-mail Institucional
              </label>
              <div className="relative">
                <Mail className="h-4 w-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/60 pl-10 pr-3.5 py-2.5 text-sm text-slate-900 focus:bg-white focus:border-ces-green focus:outline-none focus:ring-2 focus:ring-ces-green/20"
                  placeholder="portaria@cooperativaeducacionalsarom.com"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1.5">
                Senha de Acesso
              </label>
              <div className="relative">
                <Lock className="h-4 w-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/60 pl-10 pr-3.5 py-2.5 text-sm text-slate-900 focus:bg-white focus:border-ces-green focus:outline-none focus:ring-2 focus:ring-ces-green/20"
                  placeholder="••••••••"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full mt-2 inline-flex items-center justify-center gap-2 rounded-xl bg-ces-green px-4 py-3 text-sm font-bold text-white shadow-md shadow-ces-green/25 hover:bg-ces-greenDark focus:outline-none focus:ring-2 focus:ring-ces-green/40 disabled:opacity-60 transition-all"
            >
              <span>{loading ? 'Autenticando...' : 'Entrar no Sistema'}</span>
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>

          <div className="mt-6 pt-5 border-t border-slate-100 text-center">
            <p className="text-[11px] text-slate-400">
              Ambiente local pré-configurado com credenciais padrão de demonstração.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
