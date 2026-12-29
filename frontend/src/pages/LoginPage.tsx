import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  ShieldCheck,
} from 'lucide-react';
import { apiRequest, setStoredSession } from '../lib/api';
import { TokenResponse } from '../types';

export function LoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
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
    <div className="min-h-[100dvh] bg-[#F3F5F8] flex flex-col justify-between sm:justify-center relative overflow-hidden">
      {/* Faixa Institucional Superior (destaque visual elegante no mobile e desktop) */}
      <div className="sm:hidden bg-[#14532D] text-white px-5 pt-8 pb-14 relative overflow-hidden">
        <div
          aria-hidden="true"
          className="absolute -right-12 -top-12 h-44 w-44 rounded-full bg-emerald-600/20 blur-2xl"
        />
        <div
          aria-hidden="true"
          className="absolute right-8 bottom-2 h-24 w-24 rounded-full bg-amber-400/15 blur-xl"
        />
        <div className="relative z-10 flex items-center gap-3.5">
          <div className="h-14 w-14 rounded-2xl bg-white p-2 shadow-md flex items-center justify-center shrink-0">
            <img
              src="/logo-ces.png"
              alt="CES - Cooperativa Educacional Sarom"
              className="h-full w-full object-contain"
            />
          </div>
          <div className="min-w-0">
            <span className="inline-block rounded-md bg-white/15 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-100">
              Portal Institucional
            </span>
            <h1 className="text-lg font-extrabold tracking-tight text-white leading-snug mt-1">
              Cooperativa Educacional Sarom
            </h1>
            <p className="text-xs text-emerald-100/85 truncate">
              Portaria Escolar & Frequência em Sala
            </p>
          </div>
        </div>
      </div>

      {/* Container Central / Folha Principal Mobile */}
      <div className="flex-1 sm:flex-initial flex flex-col justify-between sm:justify-center px-4 sm:px-6 -mt-6 sm:mt-0 pb-6 sm:py-10 z-10">
        <div className="w-full max-w-[430px] mx-auto bg-white rounded-3xl sm:rounded-2xl shadow-xl sm:shadow-lg shadow-slate-900/8 sm:border sm:border-slate-200/90 overflow-hidden">
          {/* Barra de destaque institucional no topo do card (desktop) */}
          <div className="hidden sm:block h-1.5 w-full bg-gradient-to-r from-[#14532D] via-emerald-600 to-[#F5A623]" />

          <div className="p-6 sm:p-8">
            {/* Cabeçalho interno (visível completo no desktop e compacto no mobile) */}
            <div className="hidden sm:flex flex-col items-center text-center mb-6">
              <div className="h-16 w-16 rounded-2xl bg-slate-50 border border-slate-200/80 p-2.5 flex items-center justify-center mb-3.5">
                <img
                  src="/logo-ces.png"
                  alt="CES - Cooperativa Educacional Sarom"
                  className="h-full w-full object-contain"
                />
              </div>
              <h1 className="text-xl font-extrabold tracking-tight text-slate-900">
                Cooperativa Educacional Sarom
              </h1>
              <p className="mt-1 text-xs text-slate-500">
                Sistema de Controle de Portaria e Frequência Escolar
              </p>
            </div>

            <div className="sm:hidden mb-5">
              <h2 className="text-base font-extrabold text-slate-900">
                Acesso ao Sistema
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Informe suas credenciais de Diretoria/Portaria ou Sala de Aula.
              </p>
            </div>

            {error && (
              <div className="mb-5 flex items-start gap-2.5 rounded-2xl bg-rose-50 border border-rose-200 p-3.5 text-xs font-semibold text-rose-800">
                <AlertCircle className="h-4 w-4 shrink-0 text-rose-600 mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} autoComplete="off" className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1.5">
                  E-mail institucional
                </label>
                <div className="relative flex items-center">
                  <Mail className="h-4 w-4 text-slate-400 absolute left-3.5 pointer-events-none" />
                  <input
                    type="email"
                    required
                    autoComplete="off"
                    inputMode="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full min-h-[48px] sm:min-h-[44px] rounded-xl border border-slate-300 bg-slate-50/40 focus:bg-white pl-10 pr-3.5 py-2.5 text-base sm:text-sm placeholder:text-xs sm:placeholder:text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#14532D] focus:outline-none focus:ring-2 focus:ring-emerald-700/15 transition-colors"
                    placeholder="seu.email@escola.br"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1.5">
                  Senha de acesso
                </label>
                <div className="relative flex items-center">
                  <Lock className="h-4 w-4 text-slate-400 absolute left-3.5 pointer-events-none" />
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    autoComplete="new-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full min-h-[48px] sm:min-h-[44px] rounded-xl border border-slate-300 bg-slate-50/40 focus:bg-white pl-10 pr-11 py-2.5 text-base sm:text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#14532D] focus:outline-none focus:ring-2 focus:ring-emerald-700/15 transition-colors"
                    placeholder="••••••••"
                  />
                  <button
                    type="button"
                    tabIndex={-1}
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? 'Ocultar senha' : 'Mostrar senha'}
                    className="absolute right-1.5 h-9 w-9 rounded-lg flex items-center justify-center text-slate-400 hover:text-slate-700 active:bg-slate-100 touch-manipulation"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full min-h-[48px] sm:min-h-[44px] mt-2 inline-flex items-center justify-center gap-2 rounded-xl bg-[#14532D] hover:bg-emerald-900 px-4 py-3 sm:py-2.5 text-sm font-bold text-white active:scale-[0.99] focus:outline-none disabled:opacity-60 transition-all shadow-sm shadow-emerald-950/15 touch-manipulation"
              >
                {loading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>Autenticando...</span>
                  </>
                ) : (
                  <>
                    <span>Entrar no Sistema</span>
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>
            </form>
          </div>

          <div className="bg-slate-50/90 border-t border-slate-100 px-6 py-3.5 flex items-center justify-center gap-2 text-[11px] font-medium text-slate-500">
            <ShieldCheck className="h-3.5 w-3.5 text-[#14532D] shrink-0" />
            <span>Ambiente restrito • Adequado à LGPD (RFID sem biometria)</span>
          </div>
        </div>

        <p className="sm:hidden text-center text-[11px] text-slate-400 mt-6 pb-safe">
          Cooperativa Educacional Sarom — CES
        </p>
      </div>
    </div>
  );
}
