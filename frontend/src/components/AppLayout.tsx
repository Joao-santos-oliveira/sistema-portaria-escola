import React from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import { clearStoredSession, getStoredUser } from '../lib/api';
import { User } from '../types';

const navItems = [
  { to: '/', label: 'Portaria' },
  { to: '/salas', label: '14 Salas & SIGA' },
  { to: '/analytics', label: 'Dashboards & BI' },
  { to: '/alunos', label: 'Alunos & Cartões' },
  { to: '/relatorios', label: 'Auditoria' },
  { to: '/configuracoes', label: 'Ajustes' },
];

export function AppLayout({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate();
  const user = getStoredUser<User>();

  const handleLogout = () => {
    clearStoredSession();
    navigate('/login');
  };

  return (
    <div className="min-h-screen bg-[#FAFAFB] text-slate-900 flex flex-col">
      {/* Top Navigation Bar — Minimalist & Airy */}
      <header className="sticky top-0 z-30 bg-white/85 backdrop-blur-md border-b border-slate-200/70">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-6">
          {/* Brand */}
          <div className="flex items-center gap-8 min-w-0">
            <NavLink to="/" className="flex items-center gap-3 shrink-0">
              <img
                src="/logo-ces.png"
                alt="CES Sarom"
                className="h-8 w-auto object-contain"
              />
              <div className="hidden sm:block border-l border-slate-200 pl-3">
                <span className="block text-sm font-bold tracking-tight text-slate-900 leading-none">
                  Portaria CES
                </span>
                <span className="block text-[11px] text-slate-400 font-medium mt-0.5">
                  Cooperativa Educacional Sarom
                </span>
              </div>
            </NavLink>

            {/* Clean Horizontal Tabs */}
            <nav className="flex items-center gap-1 overflow-x-auto no-scrollbar">
              {navItems.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === '/'}
                  className={({ isActive }) =>
                    `px-3.5 py-1.5 rounded-lg text-sm font-medium transition-colors whitespace-nowrap ${
                      isActive
                        ? 'bg-slate-900 text-white'
                        : 'text-slate-500 hover:text-slate-900 hover:bg-slate-100/80'
                    }`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
          </div>

          {/* Right User Area */}
          <div className="flex items-center gap-3 shrink-0">
            <span className="hidden md:inline text-xs font-medium text-slate-500">
              {user?.full_name || 'Coordenação'}
            </span>
            <button
              onClick={handleLogout}
              title="Sair"
              className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-500 hover:text-slate-900 hover:bg-slate-100 transition-colors"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Sair</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content Container — Generous Whitespace */}
      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 py-8">
        {children}
      </main>
    </div>
  );
}
