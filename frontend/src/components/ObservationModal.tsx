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
    <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-slate-100">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-base font-semibold text-slate-900">
              Observação na Planilha de Auditoria
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              {studentLabel} • {timeLabel}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3.5">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1.5">
              Sugestões rápidas (1 clique)
            </label>
            <div className="flex flex-wrap gap-1.5">
              {QUICK_SUGGESTIONS.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => setText(item)}
                  className="rounded-lg bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-ces-greenLight hover:text-ces-greenDark transition-colors text-left"
                >
                  {item}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">
              Texto da observação (aparece na tela e na planilha Excel/CSV)
            </label>
            <textarea
              rows={3}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Digite qualquer justificativa, recado do responsável ou ocorrência..."
              className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 focus:border-slate-400 focus:outline-none"
            />
          </div>

          <div className="flex items-center justify-between pt-2">
            {text ? (
              <button
                type="button"
                onClick={() => setText('')}
                className="text-xs text-rose-600 hover:underline"
              >
                Limpar observação
              </button>
            ) : (
              <span />
            )}

            <div className="flex gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-xl bg-ces-green px-4 py-2 text-xs font-semibold text-white hover:bg-ces-greenDark disabled:opacity-50"
              >
                {saving ? 'Salvando...' : 'Salvar observação'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
