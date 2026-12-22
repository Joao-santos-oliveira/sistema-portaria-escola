import { useState } from 'react';
import { ChevronDown, HelpCircle } from 'lucide-react';

interface LegendItem {
  label: string;
  badgeCls: string;
  description: string;
}

const SALAS_LEGEND: LegendItem[] = [
  {
    label: 'Presente',
    badgeCls: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    description: 'Cartão lido na sala dentro do horário normal da aula (ou presença confirmada manualmente).',
  },
  {
    label: 'Atraso tolerado',
    badgeCls: 'bg-amber-50 text-amber-800 border-amber-200',
    description: 'Cartão lido após a tolerância inicial de início, mas ainda durante a aula. Conta como presença.',
  },
  {
    label: 'Turma divergente',
    badgeCls: 'bg-orange-50 text-orange-800 border-orange-200',
    description: 'Aluno pertence a outra turma. A presença não é lançada na turma atual para evitar erro no diário.',
  },
  {
    label: 'Fora da grade',
    badgeCls: 'bg-slate-100 text-slate-600 border-slate-200',
    description: 'Cartão passado em um horário em que não há aula cadastrada na grade desta sala.',
  },
  {
    label: 'Cartão novo',
    badgeCls: 'bg-rose-50 text-rose-700 border-rose-200',
    description: 'Cartão RFID ainda não vinculado a nenhum aluno na secretaria.',
  },
];

const SIGA_LEGEND: LegendItem[] = [
  {
    label: 'SIGA OK / Simulado',
    badgeCls: 'bg-sky-50 text-sky-800 border-sky-200',
    description: 'Presença já processada para o diário Activesoft (em modo Simulado/Dry-Run apenas valida os dados sem alterar o portal).',
  },
  {
    label: 'Na fila / Retentando',
    badgeCls: 'bg-slate-100 text-slate-600 border-slate-200',
    description: 'Aguardando envio em segundo plano. Caso o portal oscile, o sistema tenta novamente sozinho.',
  },
];

const PORTARIA_LEGEND: LegendItem[] = [
  {
    label: 'Entrada',
    badgeCls: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    description: 'Primeira passagem válida do aluno no dia ou retorno após uma saída registrada.',
  },
  {
    label: 'Saída',
    badgeCls: 'bg-sky-50 text-sky-800 border-sky-200',
    description: 'Saída registrada após o tempo mínimo de permanência na escola.',
  },
  {
    label: 'Saída Bloqueada',
    badgeCls: 'bg-amber-50 text-amber-800 border-amber-200',
    description: 'Cartão passado poucos minutos após entrar (proteção automática contra leitura dupla por engano).',
  },
  {
    label: 'Repetição',
    badgeCls: 'bg-slate-100 text-slate-600 border-slate-200',
    description: 'Toque repetido em menos de 45 segundos no mesmo leitor; ignorado automaticamente.',
  },
  {
    label: 'Ignorado',
    badgeCls: 'bg-slate-100 text-slate-500 border-slate-200',
    description: 'Leitura desconsiderada manualmente pelo operador da portaria.',
  },
  {
    label: 'Cartão Desconhecido',
    badgeCls: 'bg-rose-50 text-rose-700 border-rose-200',
    description: 'Crachá ainda sem aluno vinculado; pode ser associado na aba Alunos & Cartões.',
  },
];

export function StatusLegendBox({
  variant,
  showSiga = false,
  defaultOpen = false,
}: {
  variant: 'salas' | 'portaria';
  showSiga?: boolean;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const items =
    variant === 'salas'
      ? showSiga
        ? [...SALAS_LEGEND, ...SIGA_LEGEND]
        : SALAS_LEGEND
      : PORTARIA_LEGEND;

  return (
    <div className="rounded-xl border border-slate-200 bg-white">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full px-4 py-2.5 flex items-center justify-between text-left text-xs font-semibold text-slate-600 hover:text-slate-900 transition-colors"
      >
        <span className="inline-flex items-center gap-2">
          <HelpCircle className="h-3.5 w-3.5 text-slate-400" />
          <span>Legenda: o que significa cada situação</span>
        </span>
        <ChevronDown
          className={`h-4 w-4 text-slate-400 transition-transform ${
            open ? 'rotate-180' : ''
          }`}
        />
      </button>

      {open && (
        <div className="px-4 pb-4 pt-2 border-t border-slate-100 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {items.map((it) => (
            <div
              key={it.label}
              className="rounded-lg bg-slate-50/70 border border-slate-200/70 p-3 space-y-1.5"
            >
              <span
                className={`inline-flex rounded border px-2 py-0.5 text-[11px] font-semibold ${it.badgeCls}`}
              >
                {it.label}
              </span>
              <p className="text-xs text-slate-600 leading-relaxed">
                {it.description}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
