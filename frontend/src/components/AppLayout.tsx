import React from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  Users,
  FileSpreadsheet,
  Settings,
  LogOut,
  ShieldCheck,
  Radio,
} from 'lucide-react';
import { clearStoredSession, getStoredUser } from '../lib/api';
import { User } from '../types';

const navItems = [
  { to: '/', label: 'Portaria do Dia', icon: LayoutDashboard },
  { to: '/alunos', label: 'Alunos & Cartões', icon: Users },
  { to: '/relatorios', label: 'Relatórios & Planilhas', icon: FileSpreadsheet },
  { to: '/configuracoes', label: 'Leitores & Avisos', icon: Settings },
];

export function AppLayout({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate();
  const user = getStoredUser<User>();

  const handleLogout = () => {
    clearStoredSession();
    navigate('/login');
  };

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col lg:flex-row">
      {/* Sidebar Desktop + Topbar Mobile */}
      <aside className="lg:w-72 lg:min-h-screen bg-white border-b lg:border-b-0 lg:border-r border-slate-200 flex flex-col justify-between shrink-0">
        <div>
          {/* Brand Header CES */}
          <div className="p-5 border-b border-slate-100 flex items-center justify-between lg:block">
            <div className="flex items-center gap-3.5">
              <div className="h-12 w-14 rounded-xl bg-white border border-slate-100 shadow-sm flex items-center justify-center p-1.5">
                <img
                  src="/logo-ces.png"
                  alt="Cooperativa Educacional Sarom"
                  className="max-h-full max-w-full object-contain"
                />
              </div>
              <div>
                <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-ces-amberDark bg-ces-amberLight px-2 py-0.5 rounded-full">
                  <Radio className="h-2.5 w-2.5 text-ces-green animate-pulse" />
                  RFID 125 kHz
                </span>
                <h1 className="text-sm font-extrabold text-slate-900 leading-tight mt-0.5">
                  Portaria Escolar CES
                </h1>
                <p className="text-[11px] text-slate-500 font-medium">
                  Cooperativa Educacional Sarom
                </p>
              </div>
            </div>

            <button
              onClick={handleLogout}
              className="lg:hidden inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sair
            </button>
          </div>

          {/* Navigation */}
          <nav className="p-3 flex lg:flex-col gap-1.5 overflow-x-auto">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === '/'}
                  className={({ isActive }) =>
                    `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition-all whitespace-nowrap ${
                      isActive
                        ? 'bg-ces-green text-white shadow-sm shadow-ces-green/25'
                        : 'text-slate-600 hover:bg-ces-greenLight/60 hover:text-ces-greenDark'
                    }`
                  }
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        {/* Bottom LGPD + User card */}
        <div className="hidden lg:block p-4 space-y-3 border-t border-slate-100">
          <div className="rounded-xl bg-ces-greenLight/70 border border-ces-green/15 p-3">
            <div className="flex items-center gap-2 text-ces-greenDark font-bold text-xs">
              <ShieldCheck className="h-4 w-4 text-ces-green shrink-0" />
              <span>Adequado à LGPD</span>
            </div>
            <p className="text-[11px] text-slate-600 mt-1 leading-relaxed">
              Operação 100% por cartão EM4100 sem coleta biométrica, com recuperação offline automática.
            </p>
          </div>

          <div className="flex items-center justify-between gap-2 pt-1">
            <div className="min-w-0">
              <p className="text-xs font-bold text-slate-800 truncate">
                {user?.full_name || 'Coordenação CES'}
              </p>
              <p className="text-[11px] text-slate-500 truncate">{user?.email}</p>
            </div>
            <button
              onClick={handleLogout}
              title="Encerrar sessão"
              className="p-2 rounded-lg text-slate-500 hover:text-rose-600 hover:bg-rose-50 transition-colors"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto w-full">
        {children}
      </main>
    </div>
  );
}
