import React, { useCallback, useEffect, useState } from 'react';
import {
  FileText,
  FileSpreadsheet,
  Database,
  Copy,
  Check,
  Calendar,
} from 'lucide-react';
import {
  apiRequest,
  downloadAuthenticatedFile,
  formatDateOnlyBR,
} from '../lib/api';
import { DashboardSummary } from '../types';

function getTodayISO(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function AnalyticsBiPage() {
  const [selectedDate, setSelectedDate] = useState(getTodayISO());
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [biUrl, setBiUrl] = useState('');
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState<'pdf' | 'xlsx' | 'pbids' | null>(null);

  const loadAnalytics = useCallback(async () => {
    const [summary, biInfo] = await Promise.all([
      apiRequest<DashboardSummary>(
        `/api/v1/dashboard/today?target_date=${selectedDate}`
      ),
      apiRequest<{ powerbi_web_xlsx_url: string }>(
        '/api/v1/bi/connection-info?days=30'
      ),
    ]);
    setData(summary);
    // Usa o origin real do navegador para funcionar tanto em localhost:3000 quanto no domínio HTTPS na Hetzner
    const urlObj = new URL(biInfo.powerbi_web_xlsx_url);
    setBiUrl(`${window.location.origin}${urlObj.pathname}${urlObj.search}`);
  }, [selectedDate]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  const handleDownloadDashboard = async (format: 'pdf' | 'xlsx') => {
    setBusy(format);
    try {
      await downloadAuthenticatedFile(
        `/api/v1/reports/eod-dashboard?format=${format}&target_date=${selectedDate}`,
        format === 'pdf'
          ? `dashboard_fechamento_ces_${selectedDate}.pdf`
          : `dashboard_bi_ces_${selectedDate}.xlsx`
      );
    } finally {
      setBusy(null);
    }
  };

  const handleDownloadPbids = async () => {
    setBusy('pbids');
    try {
      await downloadAuthenticatedFile(
        `/api/v1/bi/powerbi.pbids?days=30&public_origin=${encodeURIComponent(
          window.location.origin
        )}`,
        'Portaria_CES_Sarom.pbids'
      );
    } finally {
      setBusy(null);
    }
  };

  const copyBiUrl = async () => {
    await navigator.clipboard.writeText(biUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const maxHourly = Math.max(
    1,
    ...(data?.hourly_flow || []).flatMap((h) => [h.entries, h.exits])
  );

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <p className="text-xs font-medium text-slate-500">
            Fechamento Diário & Business Intelligence
          </p>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
            Painel Analítico & Power BI
          </h1>
        </div>

        <div className="inline-flex items-center gap-2 bg-white border border-slate-200 rounded-xl px-3 py-2">
          <Calendar className="h-4 w-4 text-slate-400" />
          <input
            type="date"
            value={selectedDate}
            onChange={(e) => setSelectedDate(e.target.value)}
            className="text-xs font-semibold text-slate-800 focus:outline-none"
          />
        </div>
      </div>

      {/* =================================================================== */}
      {/* 1. CENTRAL DE DOWNLOAD DE FIM DE DIA & CONECTOR POWER BI            */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Card 1: PDF Executivo */}
        <div className="bg-white rounded-2xl border border-slate-200/80 p-6 flex flex-col justify-between">
          <div>
            <div className="h-9 w-9 rounded-xl bg-ces-greenLight text-ces-green flex items-center justify-center">
              <FileText className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-semibold text-slate-900 mt-4">
              Dashboard do Dia em PDF
            </h3>
            <p className="text-xs text-slate-500 mt-1 leading-relaxed">
              Relatório executivo A4 paisagem com a marca da CES, KPIs, gráficos vetoriais e tabela por turma de{' '}
              {data ? formatDateOnlyBR(data.school_date) : selectedDate}.
            </p>
          </div>
          <button
            onClick={() => handleDownloadDashboard('pdf')}
            disabled={busy !== null}
            className="mt-5 w-full rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-slate-800 transition-colors disabled:opacity-50"
          >
            {busy === 'pdf' ? 'Gerando PDF...' : 'Baixar Dashboard PDF'}
          </button>
        </div>

        {/* Card 2: Excel Executivo com Gráficos Nativos */}
        <div className="bg-white rounded-2xl border border-slate-200/80 p-6 flex flex-col justify-between">
          <div>
            <div className="h-9 w-9 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center">
              <FileSpreadsheet className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-semibold text-slate-900 mt-4">
              Dashboard Excel (.xlsx com Gráficos)
            </h3>
            <p className="text-xs text-slate-500 mt-1 leading-relaxed">
              Planilha com gráficos nativos do Excel na 1ª aba + tabelas estruturadas (Fato Movimentações e Dimensão Alunos).
            </p>
          </div>
          <button
            onClick={() => handleDownloadDashboard('xlsx')}
            disabled={busy !== null}
            className="mt-5 w-full rounded-xl bg-ces-green px-4 py-2.5 text-xs font-semibold text-white hover:bg-ces-greenDark transition-colors disabled:opacity-50"
          >
            {busy === 'xlsx' ? 'Gerando Excel...' : 'Baixar Excel Executivo'}
          </button>
        </div>

        {/* Card 3: Microsoft Power BI Desktop (.pbids) */}
        <div className="bg-white rounded-2xl border border-slate-200/80 p-6 flex flex-col justify-between">
          <div>
            <div className="h-9 w-9 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center">
              <Database className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-semibold text-slate-900 mt-4">
              Conectar Microsoft Power BI
            </h3>
            <p className="text-xs text-slate-500 mt-1 leading-relaxed">
              Baixe o conector oficial <code className="font-mono">.pbids</code>: dê 2 cliques no Windows para abrir o Power BI Desktop já conectado ao banco da escola.
            </p>
          </div>
          <div className="mt-5 flex gap-2">
            <button
              onClick={handleDownloadPbids}
              disabled={busy !== null}
              className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-semibold text-slate-900 hover:bg-slate-100 transition-colors disabled:opacity-50"
            >
              {busy === 'pbids' ? 'Baixando...' : 'Baixar .PBIDS'}
            </button>
            <button
              onClick={copyBiUrl}
              title="Copiar URL da Fonte Web para Power BI / Excel Power Query"
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-2.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              {copied ? (
                <Check className="h-3.5 w-3.5 text-emerald-600" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
              <span>{copied ? 'Copiado' : 'URL'}</span>
            </button>
          </div>
        </div>
      </div>

      {/* =================================================================== */}
      {/* 2. PRÉVIA LIMPA DOS GRÁFICOS DO DIA                                 */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Fluxo por Horário */}
        <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 p-6">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Movimentação por Horário
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Pico de chegada: {data?.peak_entry_hour || '—'} • Permanência média:{' '}
                {data?.avg_dwell_minutes_today ?? 0} min
              </p>
            </div>
            <div className="flex items-center gap-4 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-ces-green" /> Entradas
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-sky-500" /> Saídas
              </span>
            </div>
          </div>

          <div className="h-44 flex items-end gap-2 border-b border-slate-100 pb-2">
            {(data?.hourly_flow || []).map((pt) => {
              const ePct = Math.round((pt.entries / maxHourly) * 100);
              const xPct = Math.round((pt.exits / maxHourly) * 100);
              return (
                <div
                  key={pt.hour_label}
                  className="flex-1 flex flex-col items-center"
                  title={`${pt.hour_label}: ${pt.entries} entradas, ${pt.exits} saídas`}
                >
                  <div className="w-full h-36 flex items-end justify-center gap-1">
                    <div
                      style={{ height: `${pt.entries ? Math.max(ePct, 8) : 2}%` }}
                      className={`w-2 rounded-t ${
                        pt.entries ? 'bg-ces-green' : 'bg-slate-100'
                      }`}
                    />
                    <div
                      style={{ height: `${pt.exits ? Math.max(xPct, 8) : 2}%` }}
                      className={`w-2 rounded-t ${
                        pt.exits ? 'bg-sky-500' : 'bg-slate-100'
                      }`}
                    />
                  </div>
                  <span className="mt-2 text-[10px] text-slate-400">
                    {pt.hour_label}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Presença por Turma */}
        <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 p-6">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Comparecimento por Turma
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Média geral (7 dias): {data?.avg_attendance_rate_7d ?? 0}%
              </p>
            </div>
          </div>

          <div className="space-y-4">
            {(data?.class_attendance || []).map((cls) => (
              <div key={cls.grade_class}>
                <div className="flex items-center justify-between text-xs mb-1.5">
                  <span className="font-medium text-slate-800">
                    {cls.grade_class}
                  </span>
                  <span className="text-slate-400">
                    {cls.attended_today}/{cls.total_students} ({cls.attendance_rate}%)
                  </span>
                </div>
                <div className="h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
                  <div
                    style={{ width: `${Math.min(100, cls.attendance_rate)}%` }}
                    className="h-full rounded-full bg-ces-green"
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
