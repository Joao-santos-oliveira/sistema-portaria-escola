import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Search, X } from 'lucide-react';

export interface SelectOption {
  value: string;
  label: string;
  group?: string;
}

interface CustomSelectProps {
  value: string;
  onChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  searchable?: boolean;
  searchPlaceholder?: string;
  className?: string;
  disabled?: boolean;
}

export function CustomSelect({
  value,
  onChange,
  options,
  placeholder = 'Selecionar...',
  searchable = false,
  searchPlaceholder = 'Buscar...',
  className = '',
  disabled = false,
}: CustomSelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent | TouchEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('touchstart', handleClickOutside, { passive: true });
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('touchstart', handleClickOutside);
    };
  }, []);

  const selected = options.find((o) => o.value === value);
  const filtered = options.filter((o) =>
    o.label.toLowerCase().includes(query.trim().toLowerCase())
  );

  // Group options preserving order
  const groups: { name: string | null; items: SelectOption[] }[] = [];
  for (const item of filtered) {
    const gName = item.group ?? null;
    const existing = groups.find((g) => g.name === gName);
    if (existing) {
      existing.items.push(item);
    } else {
      groups.push({ name: gName, items: [item] });
    }
  }

  return (
    <div ref={ref} className={`relative ${className}`}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          if (disabled) return;
          setOpen((prev) => !prev);
          setQuery('');
        }}
        className={`w-full min-h-[42px] sm:min-h-[38px] flex items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-left text-sm sm:text-xs font-semibold shadow-2xs focus:outline-none focus:ring-2 focus:ring-emerald-600/20 transition-all touch-manipulation ${
          disabled
            ? 'border-emerald-200/90 bg-emerald-50/60 text-emerald-950 cursor-default'
            : 'border-slate-200 bg-white text-slate-900 hover:border-slate-300'
        }`}
      >
        <span className="truncate">{selected ? selected.label : placeholder}</span>
        <ChevronDown
          className={`h-4 w-4 text-slate-400 shrink-0 transition-transform ${
            open ? 'rotate-180 text-emerald-600' : ''
          }`}
        />
      </button>

      {open && (
        <div className="absolute left-0 right-0 z-50 mt-1.5 rounded-2xl sm:rounded-xl border border-slate-200 bg-white shadow-xl overflow-hidden min-w-full sm:min-w-[220px]">
          {searchable && (
            <div className="p-2.5 sm:p-2 border-b border-slate-100 bg-slate-50/80">
              <div className="relative">
                <Search className="h-4 w-4 sm:h-3.5 sm:w-3.5 text-slate-400 absolute left-3 sm:left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={searchPlaceholder}
                  className="w-full rounded-xl sm:rounded-lg border border-slate-200 bg-white pl-9 sm:pl-8 pr-8 py-2 sm:py-1.5 text-base sm:text-xs text-slate-800 focus:outline-none focus:border-emerald-500"
                />
                {query && (
                  <button
                    type="button"
                    onClick={() => setQuery('')}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 p-0.5"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>
          )}

          <div className="max-h-64 overflow-y-auto py-1 overscroll-contain">
            {groups.length === 0 ? (
              <div className="px-3 py-5 text-center text-xs text-slate-400">
                Nenhum resultado encontrado
              </div>
            ) : (
              groups.map((grp, idx) => (
                <div key={grp.name ?? `g-${idx}`}>
                  {grp.name && (
                    <div className="px-3.5 py-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400 bg-slate-50/90 border-y border-slate-100 first:border-t-0 sticky top-0">
                      {grp.name}
                    </div>
                  )}
                  {grp.items.map((opt) => {
                    const isSelected = opt.value === value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        onClick={() => {
                          onChange(opt.value);
                          setOpen(false);
                        }}
                        className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 sm:py-2 text-left text-sm sm:text-xs transition-colors touch-manipulation ${
                          isSelected
                            ? 'bg-emerald-50 text-emerald-800 font-semibold'
                            : 'text-slate-700 hover:bg-slate-50 active:bg-slate-100'
                        }`}
                      >
                        <span className="truncate">{opt.label}</span>
                        {isSelected && <Check className="h-4 w-4 sm:h-3.5 sm:w-3.5 text-emerald-600 shrink-0" />}
                      </button>
                    );
                  })}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
