import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';

const QUICK_SUGGESTIONS = [
  'Esqueceu o cartão RFID em casa',
  'Chegou atrasado acompanhado do responsável',
  'Saída antecipada autorizada pela família',
  'Passou o cartão por engano na portaria',
  'Cartão provisório / aguardando crachá novo',
];

interface ObservationModalProps {
  open: boolean;
  studentLabel: string;
  timeLabel: string;
  initialValue: string;
  saving?: boolean;
  onClose: () => void;
  onSave: (observation: string) => Promise<void> | void;
}

export function ObservationModal({
  open,
  studentLabel,
  timeLabel,
  initialValue,
  saving = false,
  onClose,
  onSave,
}: ObservationModalProps) {
  const [text, setText] = useState(initialValue);

  useEffect(() => {
    if (open) {
      setText(initialValue);
    }
  }, [open, initialValue]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onSave(text.trim());
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
      <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-md w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-100 max-h-[90dvh] overflow-y-auto">
        <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-base font-bold text-slate-900">
              Observação na Planilha de Auditoria
            </h3>
            <p className="text-xs text-slate-500 mt-0.5 truncate">
              {studentLabel} • {timeLabel}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-2 -mr-1 rounded-xl text-slate-400 hover:text-slate-700 hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-2">
              Sugestões rápidas (1 toque)
            </label>
            <div className="flex flex-wrap gap-1.5">
              {QUICK_SUGGESTIONS.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => setText(item)}
                  className="rounded-xl bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-ces-greenLight hover:text-ces-greenDark active:scale-[0.99] transition-all text-left touch-manipulation"
                >
                  {item}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1.5">
              Texto da observação (aparece na tela e na planilha Excel/CSV)
            </label>
            <textarea
              rows={3}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Digite qualquer justificativa, recado do responsável ou ocorrência..."
              className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-base sm:text-sm text-slate-900 focus:border-slate-400 focus:outline-none"
            />
          </div>

          <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-between gap-2.5 pt-2 pb-2 sm:pb-0">
            {text ? (
              <button
                type="button"
                onClick={() => setText('')}
                className="py-2 text-xs font-semibold text-rose-600 hover:underline text-center sm:text-left"
              >
                Limpar observação
              </button>
            ) : (
              <span className="hidden sm:inline" />
            )}

            <div className="grid grid-cols-2 sm:flex gap-2 w-full sm:w-auto">
              <button
                type="button"
                onClick={onClose}
                className="min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 sm:border-0 px-4 py-2.5 sm:py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={saving}
                className="min-h-[42px] sm:min-h-0 rounded-xl bg-ces-green px-4 py-2.5 sm:py-2 text-xs font-bold text-white hover:bg-ces-greenDark disabled:opacity-50"
              >
                {saving ? 'Salvando...' : 'Salvar'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
