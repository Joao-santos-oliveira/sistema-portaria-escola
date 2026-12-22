import React, { useCallback, useEffect, useState } from 'react';
import {
  Bell,
  Cpu,
  KeyRound,
  Plus,
  Send,
  Save,
  CheckCircle2,
  AlertCircle,
  Wifi,
} from 'lucide-react';
import { apiRequest, formatDateTimeBR } from '../lib/api';
import { Device, NotificationLogItem, SystemSettings, User } from '../types';

export function SettingsPage() {
  const [settings, setSettings] = useState<SystemSettings | null>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [adapters, setAdapters] = useState<{ name: string; description: string }[]>([]);
  const [logs, setLogs] = useState<NotificationLogItem[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [saving, setSaving] = useState(false);
  const [testingWebhook, setTestingWebhook] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Nova conta de acesso (Diretoria vs Sala de Aula)
  const [newUserEmail, setNewUserEmail] = useState('');
  const [newUserName, setNewUserName] = useState('');
  const [newUserPassword, setNewUserPassword] = useState('');
  const [newUserRole, setNewUserRole] = useState<'admin' | 'sala'>('sala');

  // Novo leitor modal
  const [showDeviceModal, setShowDeviceModal] = useState(false);
  const [devCode, setDevCode] = useState('');
  const [devName, setDevName] = useState('');
  const [devLocation, setDevLocation] = useState('Portaria Secundária');
  const [devAdapter, setDevAdapter] = useState('generic_webhook');
  const [devEndpoint, setDevEndpoint] = useState('');
  const [createdTokenAlert, setCreatedTokenAlert] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    const [cfg, devs, adps, notifLogs, usersData] = await Promise.all([
      apiRequest<SystemSettings>('/api/v1/settings'),
      apiRequest<Device[]>('/api/v1/devices'),
      apiRequest<{ name: string; description: string }[]>('/api/v1/devices/adapters'),
      apiRequest<NotificationLogItem[]>('/api/v1/settings/notification-logs'),
      apiRequest<User[]>('/api/v1/auth/users'),
    ]);
    setSettings(cfg);
    setDevices(devs);
    setAdapters(adps);
    setLogs(notifLogs);
    setUsers(usersData);
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await apiRequest<SystemSettings>('/api/v1/settings', {
        method: 'PATCH',
        body: JSON.stringify(settings),
      });
      setSettings(updated);
      setFeedback({
        type: 'ok',
        text: 'Configurações do motor de acesso e webhook salvas com sucesso.',
      });
    } catch (err) {
      setFeedback({
        type: 'err',
        text: err instanceof Error ? err.message : 'Erro ao salvar configurações.',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleTestWebhook = async () => {
    setTestingWebhook(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; http_status: number }>(
        '/api/v1/settings/test-webhook',
        { method: 'POST' }
      );
      setFeedback({
        type: res.ok ? 'ok' : 'err',
        text: `Disparo de teste retornou HTTP ${res.http_status}.`,
      });
    } catch (err) {
      setFeedback({
        type: 'err',
        text: err instanceof Error ? err.message : 'Falha ao testar Webhook.',
      });
    } finally {
      setTestingWebhook(false);
    }
  };

  const handleCreateDevice = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiRequest<Device>('/api/v1/devices', {
        method: 'POST',
        body: JSON.stringify({
          device_code: devCode,
          name: devName,
          location: devLocation,
          adapter_type: devAdapter,
          endpoint_url: devEndpoint || null,
        }),
      });
      setShowDeviceModal(false);
      setDevCode('');
      setDevName('');
      setDevEndpoint('');
      if (created.plain_api_token) {
        setCreatedTokenAlert(
          `Leitor '${created.device_code}' criado! Guarde o X-Device-Token: ${created.plain_api_token}`
        );
      }
      await loadAll();
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Erro ao cadastrar dispositivo.');
    }
  };

  const handleRotateToken = async (deviceId: number) => {
    if (
      !window.confirm(
        'Gerar um novo token invalidará o token atual configurado no leitor físico. Continuar?'
      )
    ) {
      return;
    }
    const rotated = await apiRequest<Device>(
      `/api/v1/devices/${deviceId}/rotate-token`,
      { method: 'POST' }
    );
    if (rotated.plain_api_token) {
      setCreatedTokenAlert(
        `Novo X-Device-Token para '${rotated.device_code}': ${rotated.plain_api_token}`
      );
    }
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest<User>('/api/v1/auth/users', {
        method: 'POST',
        body: JSON.stringify({
          email: newUserEmail.trim(),
          full_name: newUserName.trim(),
          password: newUserPassword,
          role: newUserRole,
        }),
      });
      setNewUserEmail('');
      setNewUserName('');
      setNewUserPassword('');
      setFeedback({ type: 'ok', text: 'Conta de acesso criada com sucesso.' });
      await loadAll();
    } catch (err) {
      setFeedback({
        type: 'err',
        text: err instanceof Error ? err.message : 'Erro ao criar conta.',
      });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">
          Configurações, Perfis de Acesso & Leitores RFID
        </h2>
        <p className="text-sm text-slate-500">
          Gerencie as contas separadas da Diretoria e das Salas de Aula, os leitores 125 kHz e os parâmetros de operação.
        </p>
      </div>

      {/* Contas de Acesso: Diretoria vs Salas de Aula */}
      <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-4">
        <div>
          <h3 className="text-base font-bold text-slate-900">
            Perfis de Acesso ao Sistema (Diretoria vs. Salas de Aula)
          </h3>
          <p className="text-xs text-slate-500 mt-0.5">
            Contas com perfil <strong>Sala de Aula</strong> acessam apenas a Chamada da Turma e a Grade Horária (sem acesso a entradas/saídas da portaria, relatórios, responsáveis ou configurações).
          </p>
        </div>

        <div className="overflow-x-auto border border-slate-200 rounded-xl">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200 text-slate-500 font-semibold">
                <th className="py-2.5 px-4">Nome</th>
                <th className="py-2.5 px-4">E-mail de Login</th>
                <th className="py-2.5 px-4">Tipo de Acesso</th>
                <th className="py-2.5 px-4 text-right">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="py-2.5 px-4 font-semibold text-slate-900">{u.full_name}</td>
                  <td className="py-2.5 px-4 font-mono text-slate-600">{u.email}</td>
                  <td className="py-2.5 px-4">
                    <span
                      className={`inline-flex rounded border px-2 py-0.5 font-semibold ${
                        u.role === 'admin'
                          ? 'bg-slate-900 text-white border-slate-900'
                          : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      }`}
                    >
                      {u.role === 'admin'
                        ? 'Diretoria / Portaria (Acesso Total)'
                        : 'Sala de Aula (Apenas Chamada e Horários)'}
                    </span>
                  </td>
                  <td className="py-2.5 px-4 text-right text-slate-500">
                    {u.is_active ? 'Ativo' : 'Inativo'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <form onSubmit={handleCreateUser} className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end pt-2">
          <div className="sm:col-span-3">
            <label className="block text-xs font-semibold text-slate-700 mb-1">Nome</label>
            <input
              type="text"
              required
              value={newUserName}
              onChange={(e) => setNewUserName(e.target.value)}
              placeholder="Ex.: Professores Manhã"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div className="sm:col-span-3">
            <label className="block text-xs font-semibold text-slate-700 mb-1">E-mail</label>
            <input
              type="email"
              required
              value={newUserEmail}
              onChange={(e) => setNewUserEmail(e.target.value)}
              placeholder="sala01@escola.com"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-semibold text-slate-700 mb-1">Senha</label>
            <input
              type="password"
              required
              minLength={6}
              value={newUserPassword}
              onChange={(e) => setNewUserPassword(e.target.value)}
              placeholder="Mín. 6 caracteres"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-semibold text-slate-700 mb-1">Perfil</label>
            <select
              value={newUserRole}
              onChange={(e) => setNewUserRole(e.target.value as 'admin' | 'sala')}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold"
            >
              <option value="sala">Sala de Aula (Restrito)</option>
              <option value="admin">Diretoria (Total)</option>
            </select>
          </div>
          <div className="sm:col-span-2">
            <button
              type="submit"
              className="w-full rounded-lg bg-emerald-700 hover:bg-emerald-800 px-3 py-2 text-xs font-semibold text-white transition-colors"
            >
              Criar Conta
            </button>
          </div>
        </form>
      </div>

      {feedback && (
        <div
          className={`rounded-2xl px-4 py-3 text-xs font-semibold flex items-center justify-between border ${
            feedback.type === 'ok'
              ? 'bg-ces-greenLight border-ces-green/25 text-ces-greenDark'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.type === 'ok' ? (
              <CheckCircle2 className="h-4 w-4 text-ces-green" />
            ) : (
              <AlertCircle className="h-4 w-4 text-rose-600" />
            )}
            <span>{feedback.text}</span>
          </div>
          <button onClick={() => setFeedback(null)} className="font-bold">
            ✕
          </button>
        </div>
      )}

      {createdTokenAlert && (
        <div className="rounded-2xl bg-ces-amberLight border border-ces-amber p-4 text-xs font-mono font-bold text-slate-900 flex items-center justify-between gap-3">
          <span>{createdTokenAlert}</span>
          <button
            onClick={() => setCreatedTokenAlert(null)}
            className="text-slate-600 font-sans font-bold"
          >
            Fechar
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Parâmetros do Motor & Webhook Opcional */}
        <form
          onSubmit={handleSaveSettings}
          className="lg:col-span-6 bg-white rounded-2xl border border-slate-200/80 p-6 shadow-sm space-y-5"
        >
          <div className="flex items-center gap-2.5 border-b border-slate-100 pb-3">
            <Bell className="h-5 w-5 text-ces-green" />
            <div>
              <h3 className="text-base font-extrabold text-slate-900">
                Motor de Acesso & Avisos aos Responsáveis
              </h3>
              <p className="text-xs text-slate-500">
                Desativado por padrão conforme diretriz LGPD; ative quando desejar integrar gateway externo.
              </p>
            </div>
          </div>

          {settings && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Debounce Antena (segundos)
                  </label>
                  <input
                    type="number"
                    min={5}
                    max={600}
                    value={settings.debounce_seconds}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        debounce_seconds: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-ces-green focus:outline-none"
                  />
                  <p className="text-[11px] text-slate-400 mt-1">
                    Filtra esbarrões seguidos na antena (padrão 45s).
                  </p>
                </div>

                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Bloqueio Saída Precoce (min)
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={240}
                    value={settings.entry_exit_lock_minutes}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        entry_exit_lock_minutes: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-ces-green focus:outline-none"
                  />
                  <p className="text-[11px] text-slate-400 mt-1">
                    Impede que passar o cartão por engano (ex: 5 min após entrar) vire Saída.
                  </p>
                </div>

                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Alerta Permanência Curta (min)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={240}
                    value={settings.min_dwell_warning_minutes}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        min_dwell_warning_minutes: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-ces-green focus:outline-none"
                  />
                  <p className="text-[11px] text-slate-400 mt-1">
                    Sinaliza saídas antes desse tempo.
                  </p>
                </div>
              </div>

              <div className="pt-3 border-t border-slate-100 space-y-3">
                <label className="flex items-center justify-between rounded-xl bg-slate-50 p-3.5 border border-slate-200/70 cursor-pointer">
                  <div>
                    <span className="text-sm font-bold text-slate-900">
                      Ativar Módulo Global de Notificações (Webhook)
                    </span>
                    <p className="text-xs text-slate-500">
                      Envia avisos via Celery apenas para alunos com a chave individual habilitada.
                    </p>
                  </div>
                  <input
                    type="checkbox"
                    checked={settings.notifications_enabled}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        notifications_enabled: e.target.checked,
                      })
                    }
                    className="h-5 w-5 rounded border-slate-300 text-ces-green focus:ring-ces-green"
                  />
                </label>

                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    URL do Webhook Externo (Gateway WhatsApp / SMS / n8n / Zapier)
                  </label>
                  <input
                    type="url"
                    value={settings.webhook_url}
                    onChange={(e) =>
                      setSettings({ ...settings, webhook_url: e.target.value })
                    }
                    placeholder="https://gateway.sua-api.com/webhook/portaria-ces"
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-ces-green focus:outline-none"
                  />
                </div>

                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Segredo HMAC-SHA256 (Cabeçalho X-CES-Signature)
                  </label>
                  <input
                    type="text"
                    value={settings.webhook_secret}
                    onChange={(e) =>
                      setSettings({ ...settings, webhook_secret: e.target.value })
                    }
                    placeholder="Opcional — assina o payload JSON para validação no destino"
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-mono focus:border-ces-green focus:outline-none"
                  />
                </div>

                <div className="flex items-center gap-5 pt-1">
                  <label className="inline-flex items-center gap-2 text-xs font-bold text-slate-700">
                    <input
                      type="checkbox"
                      checked={settings.notify_on_entry}
                      onChange={(e) =>
                        setSettings({
                          ...settings,
                          notify_on_entry: e.target.checked,
                        })
                      }
                      className="h-4 w-4 rounded text-ces-green"
                    />
                    Avisar na Entrada
                  </label>

                  <label className="inline-flex items-center gap-2 text-xs font-bold text-slate-700">
                    <input
                      type="checkbox"
                      checked={settings.notify_on_exit}
                      onChange={(e) =>
                        setSettings({
                          ...settings,
                          notify_on_exit: e.target.checked,
                        })
                      }
                      className="h-4 w-4 rounded text-ces-green"
                    />
                    Avisar na Saída
                  </label>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-slate-100">
                <button
                  type="button"
                  onClick={handleTestWebhook}
                  disabled={testingWebhook || !settings.webhook_url}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                >
                  <Send className="h-3.5 w-3.5 text-ces-green" />
                  {testingWebhook ? 'Enviando...' : 'Testar Webhook'}
                </button>

                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-2 rounded-xl bg-ces-green px-5 py-2.5 text-xs font-bold text-white hover:bg-ces-greenDark shadow-sm disabled:opacity-50"
                >
                  <Save className="h-4 w-4" />
                  {saving ? 'Salvando...' : 'Salvar Configurações'}
                </button>
              </div>
            </>
          )}
        </form>

        {/* Dispositivos / Leitores RFID (Adapter Pattern) */}
        <div className="lg:col-span-6 bg-white rounded-2xl border border-slate-200/80 p-6 shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div className="flex items-center gap-2.5">
                <Cpu className="h-5 w-5 text-ces-green" />
                <div>
                  <h3 className="text-base font-extrabold text-slate-900">
                    Leitores RFID 125 kHz (Agnóstico de Hardware)
                  </h3>
                  <p className="text-xs text-slate-500">
                    Plugue qualquer terminal EM4100 escolhendo o adaptador correspondente.
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowDeviceModal(true)}
                className="inline-flex items-center gap-1 rounded-xl bg-ces-greenLight px-3 py-1.5 text-xs font-bold text-ces-greenDark hover:bg-ces-green hover:text-white transition-colors"
              >
                <Plus className="h-3.5 w-3.5" />
                Novo Leitor
              </button>
            </div>

            <div className="mt-4 space-y-3">
              {devices.map((dev) => (
                <div
                  key={dev.id}
                  className="rounded-2xl border border-slate-200/80 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-sm text-slate-900">
                        {dev.name}
                      </span>
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                        {dev.device_code}
                      </span>
                      {dev.is_online && (
                        <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700">
                          <Wifi className="h-3 w-3" /> Online
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Adaptador: <strong className="text-slate-700">{dev.adapter_type}</strong> •{' '}
                      {dev.location}
                    </p>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Última leitura: {formatDateTimeBR(dev.last_seen_at)}
                    </p>
                  </div>

                  <button
                    onClick={() => handleRotateToken(dev.id)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-bold text-slate-600 hover:bg-slate-50 shrink-0"
                  >
                    <KeyRound className="h-3.5 w-3.5 text-ces-amberDark" />
                    Gerar Novo Token
                  </button>
                </div>
              ))}
            </div>
          </div>

          <div className="mt-6 rounded-xl bg-slate-50 border border-slate-200/60 p-3.5 text-xs text-slate-600">
            <strong className="text-slate-800">Adaptadores pré-instalados:</strong>
            <ul className="mt-1 space-y-1 list-disc list-inside text-[11px]">
              {adapters.map((a) => (
                <li key={a.name}>
                  <code className="font-mono font-bold text-ces-greenDark">{a.name}</code>:{' '}
                  {a.description}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      {/* Histórico Recente da Fila de Notificações */}
      <div className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-sm">
        <h3 className="text-base font-extrabold text-slate-900 mb-1">
          Auditoria de Avisos Enviados (Fila Celery)
        </h3>
        <p className="text-xs text-slate-500 mb-4">
          Últimos disparos realizados pelo worker assíncrono para os responsáveis cadastrados.
        </p>

        {logs.length === 0 ? (
          <p className="text-xs text-slate-400 py-4">
            Nenhuma notificação enfileirada até o momento (módulo opcional desativado por padrão).
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-slate-50 font-bold uppercase text-slate-500 border-b border-slate-100">
                <tr>
                  <th className="py-2.5 px-3">Data/Hora</th>
                  <th className="py-2.5 px-3">Aluno</th>
                  <th className="py-2.5 px-3">Responsável</th>
                  <th className="py-2.5 px-3">Status</th>
                  <th className="py-2.5 px-3">HTTP / Tentativas</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {logs.map((item) => (
                  <tr key={item.id}>
                    <td className="py-2.5 px-3">{formatDateTimeBR(item.created_at)}</td>
                    <td className="py-2.5 px-3 font-bold text-slate-800">
                      {item.student_name} ({item.event_type === 'ENTRY' ? 'Entrada' : 'Saída'})
                    </td>
                    <td className="py-2.5 px-3">
                      {item.guardian_name} • {item.guardian_phone}
                    </td>
                    <td className="py-2.5 px-3 font-bold">{item.status}</td>
                    <td className="py-2.5 px-3">
                      {item.response_code || '—'} ({item.attempts}x)
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Modal Novo Dispositivo */}
      {showDeviceModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl">
            <h3 className="text-lg font-extrabold text-slate-900">
              Cadastrar Novo Leitor RFID
            </h3>
            <form onSubmit={handleCreateDevice} className="mt-4 space-y-3.5">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Código Identificador *
                </label>
                <input
                  type="text"
                  required
                  value={devCode}
                  onChange={(e) => setDevCode(e.target.value)}
                  placeholder="portaria-lateral-02"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-mono"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Nome Amigável *
                </label>
                <input
                  type="text"
                  required
                  value={devName}
                  onChange={(e) => setDevName(e.target.value)}
                  placeholder="Totem Portão Educação Infantil"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Adaptador de Protocolo
                </label>
                <select
                  value={devAdapter}
                  onChange={(e) => setDevAdapter(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                >
                  {adapters.map((a) => (
                    <option key={a.name} value={a.name}>
                      {a.name} — {a.description}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  URL de Pull Sync (Opcional — caso acessível via VPN/LAN)
                </label>
                <input
                  type="url"
                  value={devEndpoint}
                  onChange={(e) => setDevEndpoint(e.target.value)}
                  placeholder="http://192.168.1.50:8080"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowDeviceModal(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-bold text-slate-600"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-ces-green px-4 py-2 text-xs font-bold text-white"
                >
                  Criar Leitor
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
