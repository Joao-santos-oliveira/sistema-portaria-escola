import React, { useEffect, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  BarChart3,
  BookOpenCheck,
  Building2,
  CalendarDays,
  FileSpreadsheet,
  LayoutGrid,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react';
import { clearStoredSession, getStoredUser } from '../lib/api';
import { User } from '../types';

interface NavItem {
  to: string;
  label: string;
  shortLabel: string;
  icon: React.ComponentType<{ className?: string }>;
  end: boolean;
}

const portariaNavItems: NavItem[] = [
  { to: '/portaria', label: 'Portaria', shortLabel: 'Portaria', icon: ShieldCheck, end: true },
  { to: '/alunos', label: 'Alunos e Cartões', shortLabel: 'Alunos', icon: Users, end: false },
  { to: '/analytics', label: 'Dashboards e BI', shortLabel: 'BI', icon: BarChart3, end: false },
  { to: '/relatorios', label: 'Auditoria e Planilhas', shortLabel: 'Auditoria', icon: FileSpreadsheet, end: false },
  { to: '/configuracoes', label: 'Configurações', shortLabel: 'Ajustes', icon: Settings, end: false },
];

const salasAdminNavItems: NavItem[] = [
  { to: '/salas', label: 'Chamada da Turma', shortLabel: 'Chamada', icon: BookOpenCheck, end: true },
  { to: '/salas/grade', label: 'Grade Horária', shortLabel: 'Grade', icon: CalendarDays, end: false },
  { to: '/salas/direcao', label: 'Controle da Direção', shortLabel: 'Direção', icon: Building2, end: false },
];

const salasRestrictedNavItems: NavItem[] = [
  { to: '/salas', label: 'Chamada da Turma', shortLabel: 'Chamada', icon: BookOpenCheck, end: true },
  { to: '/salas/grade', label: 'Grade Horária', shortLabel: 'Grade', icon: CalendarDays, end: false },
];

export function AppLayout({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  const user = getStoredUser<User>();
  const isSalaRole = user?.role === 'sala';
  const isHub = location.pathname === '/';
  const isSalas = location.pathname.startsWith('/salas');

  useEffect(() => {
    setMobileDrawerOpen(false);
  }, [location.pathname]);

  const handleLogout = () => {
    clearStoredSession();
    navigate('/login');
  };

  const activeItems = isSalas
    ? isSalaRole
      ? salasRestrictedNavItems
      : salasAdminNavItems
    : portariaNavItems;

  const currentModuleTitle = isHub
    ? 'Painel Central'
    : isSalas
    ? 'Frequência nas Salas'
    : 'Portaria Escolar';

  return (
    <div className="min-h-[100dvh] bg-[#F3F5F8] text-slate-900 flex flex-col overflow-x-hidden">
      {/* Cabeçalho Responsivo */}
      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur-md border-b border-slate-200/90 shadow-2xs">
        <div className="w-full max-w-[1760px] mx-auto px-4 sm:px-8 lg:px-12 2xl:px-16 h-16 md:h-auto md:py-3 xl:py-0 xl:h-20 flex flex-wrap xl:flex-nowrap items-center justify-between gap-y-2.5 gap-x-3">
          {/* Marca */}
          <div className="flex items-center gap-3 sm:gap-6 min-w-0">
            <NavLink
              to={isSalaRole ? '/salas' : '/'}
              className="flex items-center gap-2.5 sm:gap-3.5 min-w-0"
            >
              <img
                src="/logo-ces.png"
                alt="CES Sarom"
                className="h-8 sm:h-10 w-auto object-contain shrink-0"
              />
              <div className="border-l border-slate-200 pl-2.5 sm:pl-3.5 min-w-0">
                <span className="block text-sm sm:text-base font-bold tracking-tight text-slate-900 leading-tight truncate">
                  {isHub ? 'CES Sarom' : isSalas ? 'Salas CES' : 'Portaria CES'}
                </span>
                <span className="block text-[11px] sm:text-xs text-slate-500 font-medium truncate">
                  <span className="sm:hidden">{currentModuleTitle}</span>
                  <span className="hidden sm:inline">Cooperativa Educacional Sarom</span>
                </span>
              </div>
            </NavLink>
          </div>

          {/* Navegação Desktop / Tablet (md+) — Subdivisão limpa entre Portaria e Salas */}
          {!isHub && (
            <nav className="hidden md:flex order-3 xl:order-2 w-full xl:w-auto xl:flex-1 items-center gap-1.5 overflow-x-auto no-scrollbar border-t xl:border-t-0 border-slate-100 pt-2.5 xl:pt-0">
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

          {/* Área Direita (Desktop: Usuário + Sair | Mobile: Início rápido + Menu) */}
          <div className="order-2 xl:order-3 flex items-center gap-2 sm:gap-3.5 shrink-0">
            <div className="hidden md:flex items-center gap-2.5 text-xs">
              <span className="font-semibold text-slate-800 text-sm truncate max-w-[200px]">
                {user?.full_name || 'Coordenação'}
              </span>
              <span className="rounded-md bg-slate-100 border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600">
                {isSalaRole ? 'Sala de Aula' : 'Diretoria'}
              </span>
            </div>

            {!isHub && !isSalaRole && (
              <NavLink
                to="/"
                className="md:hidden inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-xs font-bold text-slate-700 active:bg-slate-100 touch-manipulation"
              >
                <LayoutGrid className="h-3.5 w-3.5 text-emerald-700" />
                <span>Início</span>
              </NavLink>
            )}

            <button
              onClick={handleLogout}
              title="Sair"
              className={`${
                isHub ? 'inline-flex' : 'hidden md:inline-flex'
              } items-center gap-1.5 rounded-xl border border-slate-200 px-3 sm:px-3.5 py-2 text-xs font-semibold text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition-colors`}
            >
              <LogOut className="h-4 w-4" />
              <span>Sair</span>
            </button>

            {!isHub && (
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(true)}
                aria-label="Abrir menu de navegação"
                className="md:hidden inline-flex items-center justify-center h-9 w-9 rounded-xl border border-slate-200 bg-slate-50/80 text-slate-700 active:bg-slate-100 touch-manipulation"
              >
                <Menu className="h-5 w-5" />
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Gaveta de Menu Mobile (< md) */}
      {mobileDrawerOpen && (
        <div className="md:hidden fixed inset-0 z-50 flex justify-end">
          <div
            className="fixed inset-0 bg-slate-900/45 backdrop-blur-xs"
            onClick={() => setMobileDrawerOpen(false)}
          />
          <aside className="relative w-[84%] max-w-xs bg-white h-full shadow-2xl flex flex-col justify-between p-5 pb-safe z-10">
            <div className="space-y-5 overflow-y-auto">
              <div className="flex items-center justify-between border-b border-slate-100 pb-4">
                <div className="min-w-0">
                  <p className="text-sm font-bold text-slate-900 truncate">
                    {user?.full_name || 'Coordenação'}
                  </p>
                  <span className="mt-1 inline-flex rounded-md bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                    Perfil: {isSalaRole ? 'Sala de Aula' : 'Diretoria'}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setMobileDrawerOpen(false)}
                  className="h-9 w-9 rounded-xl border border-slate-200 flex items-center justify-center text-slate-500"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="space-y-1.5">
                {!isSalaRole && (
                  <NavLink
                    to="/"
                    className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-3 text-sm font-bold text-slate-800 mb-3"
                  >
                    <LayoutGrid className="h-4 w-4 text-emerald-700 shrink-0" />
                    <span>Tela Inicial (Módulos)</span>
                  </NavLink>
                )}

                <p className="px-2 pb-1 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  {isSalas ? 'Módulo de Salas' : 'Módulo de Portaria'}
                </p>

                {activeItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.end}
                      className={({ isActive }) =>
                        `flex items-center gap-3 rounded-xl px-3.5 py-3 text-sm font-semibold transition-colors ${
                          isActive
                            ? isSalas
                              ? 'bg-emerald-700 text-white'
                              : 'bg-slate-900 text-white'
                            : 'text-slate-700 hover:bg-slate-100'
                        }`
                      }
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      <span>{item.label}</span>
                    </NavLink>
                  );
                })}
              </div>
            </div>

            <div className="pt-4 border-t border-slate-100">
              <button
                type="button"
                onClick={handleLogout}
                className="w-full flex items-center justify-center gap-2 rounded-xl border border-rose-200 bg-rose-50/70 px-4 py-3 text-sm font-bold text-rose-700 active:bg-rose-100"
              >
                <LogOut className="h-4 w-4" />
                <span>Sair da Conta</span>
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Conteúdo Principal */}
      <main
        className={`flex-1 w-full max-w-[1760px] mx-auto px-3.5 sm:px-8 lg:px-12 2xl:px-16 py-4 sm:py-8 ${
          !isHub ? 'pb-24 md:pb-8' : 'pb-8'
        }`}
      >
        {children}
      </main>

      {/* Barra de Navegação Inferior Fixa no Mobile (< md, exceto no Hub) */}
      {!isHub && (
        <nav
          aria-label="Navegação rápida mobile"
          className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-white/95 backdrop-blur-md border-t border-slate-200/90 pb-safe shadow-[0_-4px_16px_rgba(15,23,42,0.05)]"
        >
          <div className="grid grid-flow-col auto-cols-fr items-stretch px-1.5 py-1">
            {activeItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `flex flex-col items-center justify-center gap-0.5 py-1.5 px-1 rounded-xl transition-colors touch-manipulation ${
                      isActive
                        ? isSalas
                          ? 'text-emerald-700 bg-emerald-50/90'
                          : 'text-slate-900 bg-slate-100'
                        : 'text-slate-500 active:bg-slate-50'
                    }`
                  }
                >
                  <Icon className="h-5 w-5 shrink-0" />
                  <span className="text-[10px] font-bold tracking-tight truncate max-w-full">
                    {item.shortLabel}
                  </span>
                </NavLink>
              );
            })}
          </div>
        </nav>
      )}
    </div>
  );
}
