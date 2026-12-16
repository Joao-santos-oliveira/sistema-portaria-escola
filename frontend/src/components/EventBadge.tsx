import React from 'react';
import { AccessEventType } from '../types';

const CONFIG: Record<
  AccessEventType,
  { label: string; dot: string; badge: string }
> = {
  ENTRY: {
    label: 'Entrada',
    dot: 'bg-emerald-500',
    badge: 'bg-emerald-50/80 text-emerald-800 border-emerald-200/60',
  },
  EXIT: {
    label: 'Saída',
    dot: 'bg-sky-500',
    badge: 'bg-sky-50/80 text-sky-800 border-sky-200/60',
  },
  DUPLICATE: {
    label: 'Repetição',
    dot: 'bg-slate-400',
    badge: 'bg-slate-50 text-slate-600 border-slate-200/80',
  },
  BLOCKED_EARLY_EXIT: {
    label: 'Saída bloqueada',
    dot: 'bg-amber-500',
    badge: 'bg-amber-50/80 text-amber-800 border-amber-200/70',
  },
  IGNORED_BY_OPERATOR: {
    label: 'Desfeito',
    dot: 'bg-slate-300',
    badge: 'bg-slate-50 text-slate-400 border-slate-200/60 line-through',
  },
  UNKNOWN_CARD: {
    label: 'Cartão novo',
    dot: 'bg-orange-500',
    badge: 'bg-orange-50/80 text-orange-800 border-orange-200/70',
  },
  IGNORED_INACTIVE: {
    label: 'Inativo',
    dot: 'bg-rose-400',
    badge: 'bg-rose-50/80 text-rose-700 border-rose-200/60',
  },
};

export function EventBadge({ type }: { type: AccessEventType }) {
  const cfg = CONFIG[type] || CONFIG.UNKNOWN_CARD;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${cfg.badge}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} />
      {cfg.label}
    </span>
  );
}
