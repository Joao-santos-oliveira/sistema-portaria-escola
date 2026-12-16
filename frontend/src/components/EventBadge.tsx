import React from 'react';
import { AccessEventType } from '../types';
import {
  ArrowDownLeft,
  ArrowUpRight,
  CopyCheck,
  HelpCircle,
  ShieldAlert,
  Ban,
  UserX,
} from 'lucide-react';

const CONFIG: Record<
  AccessEventType,
  { label: string; classes: string; Icon: React.ElementType }
> = {
  ENTRY: {
    label: 'Entrada',
    classes: 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-600/20',
    Icon: ArrowDownLeft,
  },
  EXIT: {
    label: 'Saída',
    classes: 'bg-sky-50 text-sky-800 ring-1 ring-sky-600/20',
    Icon: ArrowUpRight,
  },
  DUPLICATE: {
    label: 'Repetição / Ruído',
    classes: 'bg-slate-100 text-slate-600 ring-1 ring-slate-400/25',
    Icon: CopyCheck,
  },
  BLOCKED_EARLY_EXIT: {
    label: 'Saída Precoce Bloqueada',
    classes: 'bg-amber-50 text-amber-900 ring-1 ring-amber-500/35',
    Icon: ShieldAlert,
  },
  IGNORED_BY_OPERATOR: {
    label: 'Ignorado (Engano)',
    classes: 'bg-slate-100 text-slate-500 line-through ring-1 ring-slate-300',
    Icon: Ban,
  },
  UNKNOWN_CARD: {
    label: 'Cartão Não Associado',
    classes: 'bg-orange-50 text-orange-800 ring-1 ring-orange-500/30',
    Icon: HelpCircle,
  },
  IGNORED_INACTIVE: {
    label: 'Aluno Inativo',
    classes: 'bg-rose-50 text-rose-700 ring-1 ring-rose-500/25',
    Icon: UserX,
  },
};

export function EventBadge({ type }: { type: AccessEventType }) {
  const cfg = CONFIG[type] || CONFIG.UNKNOWN_CARD;
  const Icon = cfg.Icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${cfg.classes}`}
    >
      <Icon className="h-3.5 w-3.5" />
      {cfg.label}
    </span>
  );
}
