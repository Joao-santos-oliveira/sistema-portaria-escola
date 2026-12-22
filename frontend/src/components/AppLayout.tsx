import React from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  BarChart3,
  BookOpenCheck,
  Building2,
  CalendarDays,
  FileSpreadsheet,
  LayoutGrid,
  LogOut,
  Settings,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { clearStoredSession, getStoredUser } from '../lib/api';
import { User } from '../types';

const portariaNavItems = [
  { to: '/portaria', label: 'Portaria', icon: ShieldCheck, end: true },
  { to: '/alunos', label: 'Alunos e Cartões', icon: Users, end: false },
  { to: '/analytics', label: 'Dashboards e BI', icon: BarChart3, end: false },
  { to: '/relatorios', label: 'Auditoria e Planilhas', icon: FileSpreadsheet, end: false },
  { to: '/configuracoes', label: 'Configurações', icon: Settings, end: false },
];

const salasAdminNavItems = [
  { to: '/salas', label: 'Chamada da Turma', icon: BookOpenCheck, end: true },
  { to: '/salas/grade', label: 'Grade Horária', icon: CalendarDays, end: false },
  { to: '/salas/direcao', label: 'Controle da Direção', icon: Building2, end: false },
];

const salasRestrictedNavItems = [
  { to: '/salas', label: 'Chamada da Turma', icon: BookOpenCheck, end: true },
  { to: '/salas/grade', label: 'Grade Horária', icon: CalendarDays, end: false },
];

export function AppLayout({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate();
  const location = useLocation();
  const user = getStoredUser<User>();
  const isSalaRole = user?.role === 'sala';
  const isHub = location.pathname === '/';
  const isSalas = location.pathname.startsWith('/salas');

  const handleLogout = () => {
    clearStoredSession();
    navigate('/login');
  };

  const activeItems = isSalas
    ? isSalaRole
      ? salasRestrictedNavItems
      : salasAdminNavItems
    : portariaNavItems;

  return (
    <div className="min-h-screen bg-[#F3F5F8] text-slate-900 flex flex-col overflow-x-hidden">
      {/* Cabeçalho Branco Responsivo com Margens Equilibradas em Qualquer Tela */}
      <header className="sticky top-0 z-30 bg-white border-b border-slate-200 shadow-2xs">
        <div className="w-full max-w-[1760px] mx-auto px-4 sm:px-8 lg:px-12 2xl:px-16 py-3 xl:py-0 xl:h-20 flex flex-wrap xl:flex-nowrap items-center justify-between gap-y-2.5 gap-x-6">
          {/* Marca */}
          <div className="flex items-center gap-6 xl:gap-8 min-w-0">
            <NavLink
              to={isSalaRole ? '/salas' : '/'}
              className="flex items-center gap-3.5 shrink-0"
            >
              <img
                src="/logo-ces.png"
                alt="CES Sarom"
                className="h-9 sm:h-10 w-auto object-contain"
              />
              <div className="hidden sm:block border-l border-slate-200 pl-3.5">
                <span className="block text-base font-bold tracking-tight text-slate-900 leading-tight">
                  Portaria CES
                </span>
                <span className="block text-xs text-slate-500 font-medium">
                  Cooperativa Educacional Sarom
                </span>
              </div>
            </NavLink>
          </div>

          {/* Navegação Responsiva: na mesma linha em telas amplas (xl+) e em faixa própria sem aperto em notebooks menores/tablets/celulares */}
          {!isHub && (
            <nav className="order-3 xl:order-2 w-full xl:w-auto xl:flex-1 flex items-center gap-1.5 overflow-x-auto no-scrollbar border-t xl:border-t-0 border-slate-100 pt-2.5 xl:pt-0">
              {!isSalaRole && (
                <NavLink
                  to="/"
                  className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-sm font-semibold text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition-colors whitespace-nowrap mr-1.5 border border-slate-200 shrink-0"
                >
                  <LayoutGrid className="h-4 w-4 text-emerald-700" />
                  <span>Início</span>
                </NavLink>
              )}

              {activeItems.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      `inline-flex items-center gap-2 px-3.5 sm:px-4 py-2 rounded-xl text-sm font-semibold transition-all whitespace-nowrap shrink-0 ${
                        isActive
                          ? isSalas
                            ? 'bg-emerald-700 text-white shadow-xs'
                            : 'bg-slate-900 text-white shadow-xs'
                          : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
                      }`
                    }
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
            </nav>
          )}

          {/* Área Direita do Usuário */}
          <div className="order-2 xl:order-3 flex items-center gap-3 sm:gap-4 shrink-0">
            <div className="hidden md:flex items-center gap-2.5 text-xs">
              <span className="font-semibold text-slate-800 text-sm truncate max-w-[200px]">
                {user?.full_name || 'Coordenação'}
              </span>
              <span className="rounded-md bg-slate-100 border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600">
                {isSalaRole ? 'Sala de Aula' : 'Diretoria'}
              </span>
            </div>

            <button
              onClick={handleLogout}
              title="Sair"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 sm:px-3.5 py-2 text-xs font-semibold text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition-colors"
            >
              <LogOut className="h-4 w-4" />
              <span className="hidden sm:inline">Sair</span>
            </button>
          </div>
        </div>
      </header>

      {/* Conteúdo Principal com Margens Responsivas e Limite Seguro p/ Ultrawide */}
      <main className="flex-1 w-full max-w-[1760px] mx-auto px-4 sm:px-8 lg:px-12 2xl:px-16 py-6 sm:py-8">
        {children}
      </main>
    </div>
  );
}
