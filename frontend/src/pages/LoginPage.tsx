import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertCircle } from 'lucide-react';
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
      navigate(data.user.role === 'sala' ? '/salas' : '/');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha na autenticação.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F3F4F6] flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-sm border border-slate-200 overflow-hidden">
        <div className="p-8">
          <div className="flex flex-col items-center text-center">
            <img
              src="/logo-ces.png"
              alt="CES - Cooperativa Educacional Sarom"
              className="h-16 w-auto object-contain mb-4"
            />
            <h1 className="text-xl font-bold text-slate-900">
              Cooperativa Educacional Sarom
            </h1>
            <p className="mt-1 text-xs text-slate-500">
              Entre com sua conta de Diretoria/Portaria ou de Sala de Aula
            </p>
          </div>

          {error && (
            <div className="mt-5 flex items-start gap-2.5 rounded-lg bg-rose-50 border border-rose-200 p-3 text-xs font-medium text-rose-800">
              <AlertCircle className="h-4 w-4 shrink-0 text-rose-600 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                E-mail
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-emerald-700 focus:outline-none focus:ring-2 focus:ring-emerald-700/15"
                placeholder="usuario@cooperativaeducacionalsarom.com"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                Senha
              </label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-emerald-700 focus:outline-none focus:ring-2 focus:ring-emerald-700/15"
                placeholder="••••••••"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full mt-2 rounded-lg bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-800 focus:outline-none disabled:opacity-60 transition-colors"
            >
              {loading ? 'Entrando...' : 'Entrar'}
            </button>
          </form>

          {/* Atalho rápido de perfis no ambiente de demonstração */}
          <div className="mt-6 pt-5 border-t border-slate-100 space-y-2">
            <p className="text-[11px] font-medium text-slate-400 text-center">
              Perfis pré-configurados neste ambiente:
            </p>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => {
                  setEmail('portaria@cooperativaeducacionalsarom.com');
                  setPassword('Sarom@2026!');
                }}
                className={`rounded-lg border px-2.5 py-2 text-xs font-semibold transition-colors ${
                  email.startsWith('portaria@')
                    ? 'border-emerald-600 bg-emerald-50 text-emerald-900'
                    : 'border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100'
                }`}
              >
                Diretoria / Portaria
              </button>
              <button
                type="button"
                onClick={() => {
                  setEmail('salas@cooperativaeducacionalsarom.com');
                  setPassword('Salas@2026!');
                }}
                className={`rounded-lg border px-2.5 py-2 text-xs font-semibold transition-colors ${
                  email.startsWith('salas@')
                    ? 'border-emerald-600 bg-emerald-50 text-emerald-900'
                    : 'border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100'
                }`}
              >
                Salas de Aula (Restrito)
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
