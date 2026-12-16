import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Plus,
  Search,
  Upload,
  CreditCard,
  Edit3,
  Bell,
  BellOff,
  Radio,
  Trash2,
  UserPlus,
  CheckCircle2,
  AlertCircle,
} from 'lucide-react';
import { apiRequest, formatTimeBR } from '../lib/api';
import { Student, UnknownCardRead } from '../types';

export function StudentsPage() {
  const [students, setStudents] = useState<Student[]>([]);
  const [classes, setClasses] = useState<string[]>([]);
  const [unknownCards, setUnknownCards] = useState<UnknownCardRead[]>([]);
  const [search, setSearch] = useState('');
  const [selectedClass, setSelectedClass] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Modal de Criação / Edição de Aluno + Responsáveis
  const [editingStudent, setEditingStudent] = useState<Student | null>(null);
  const [showStudentModal, setShowStudentModal] = useState(false);
  const [fullName, setFullName] = useState('');
  const [enrollmentCode, setEnrollmentCode] = useState('');
  const [gradeClass, setGradeClass] = useState('');
  const [cardUid, setCardUid] = useState('');
  const [isActive, setIsActive] = useState(true);
  const [notifyGuardians, setNotifyGuardians] = useState(false);
  const [notes, setNotes] = useState('');

  // Novo responsável dentro do modal do aluno
  const [gName, setGName] = useState('');
  const [gRel, setGRel] = useState('Mãe / Pai');
  const [gPhone, setGPhone] = useState('');
  const [gEmail, setGEmail] = useState('');

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (search.trim()) params.set('search', search.trim());
      if (selectedClass) params.set('grade_class', selectedClass);
      if (statusFilter === 'active') params.set('is_active', 'true');
      if (statusFilter === 'inactive') params.set('is_active', 'false');

      const [stList, clsList, unkList] = await Promise.all([
        apiRequest<Student[]>(`/api/v1/students?${params.toString()}`),
        apiRequest<string[]>('/api/v1/students/classes'),
        apiRequest<UnknownCardRead[]>('/api/v1/students/unknown-cards'),
      ]);
      setStudents(stList);
      setClasses(clsList);
      setUnknownCards(unkList);
    } catch (err) {
      setMessage({
        type: 'err',
        text: err instanceof Error ? err.message : 'Erro ao carregar alunos.',
      });
    } finally {
      setLoading(false);
    }
  }, [search, selectedClass, statusFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const refreshUnknownCards = async () => {
    const unk = await apiRequest<UnknownCardRead[]>('/api/v1/students/unknown-cards');
    setUnknownCards(unk);
    if (unk.length > 0) {
      setCardUid(unk[0].card_uid);
    }
  };

  const openCreateModal = (prefillUid = '') => {
    setEditingStudent(null);
    setFullName('');
    setEnrollmentCode('');
    setGradeClass(selectedClass || '6º Ano A');
    setCardUid(prefillUid);
    setIsActive(true);
    setNotifyGuardians(false);
    setNotes('');
    setGName('');
    setGPhone('');
    setGEmail('');
    setShowStudentModal(true);
  };

  const openEditModal = (st: Student) => {
    setEditingStudent(st);
    setFullName(st.full_name);
    setEnrollmentCode(st.enrollment_code);
    setGradeClass(st.grade_class);
    setCardUid(st.card_uid || '');
    setIsActive(st.is_active);
    setNotifyGuardians(st.notify_guardians);
    setNotes(st.notes || '');
    setGName('');
    setGPhone('');
    setGEmail('');
    setShowStudentModal(true);
  };

  const handleSaveStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    setMessage(null);
    try {
      if (editingStudent) {
        const updated = await apiRequest<Student>(
          `/api/v1/students/${editingStudent.id}`,
          {
            method: 'PATCH',
            body: JSON.stringify({
              full_name: fullName,
              enrollment_code: enrollmentCode,
              grade_class: gradeClass,
              card_uid: cardUid.trim() || null,
              clear_card: !cardUid.trim(),
              is_active: isActive,
              notify_guardians: notifyGuardians,
              notes: notes || null,
            }),
          }
        );
        setEditingStudent(updated);
        setMessage({ type: 'ok', text: `Cadastro de ${updated.full_name} atualizado.` });
      } else {
        const created = await apiRequest<Student>('/api/v1/students', {
          method: 'POST',
          body: JSON.stringify({
            full_name: fullName,
            enrollment_code: enrollmentCode,
            grade_class: gradeClass,
            card_uid: cardUid.trim() || null,
            is_active: isActive,
            notify_guardians: notifyGuardians,
            notes: notes || null,
          }),
        });
        if (gName.trim() && gPhone.trim()) {
          await apiRequest('/api/v1/students/guardians', {
            method: 'POST',
            body: JSON.stringify({
              student_id: created.id,
              full_name: gName.trim(),
              relationship_type: gRel,
              phone: gPhone.trim(),
              email: gEmail.trim() || null,
              receive_notifications: true,
            }),
          });
        }
        setMessage({ type: 'ok', text: `Aluno ${created.full_name} cadastrado com sucesso!` });
      }
      setShowStudentModal(false);
      await loadData();
    } catch (err) {
      setMessage({
        type: 'err',
        text: err instanceof Error ? err.message : 'Erro ao salvar aluno.',
      });
    }
  };

  const handleAddGuardianToExisting = async () => {
    if (!editingStudent || !gName.trim() || !gPhone.trim()) return;
    try {
      await apiRequest('/api/v1/students/guardians', {
        method: 'POST',
        body: JSON.stringify({
          student_id: editingStudent.id,
          full_name: gName.trim(),
          relationship_type: gRel,
          phone: gPhone.trim(),
          email: gEmail.trim() || null,
          receive_notifications: true,
        }),
      });
      const refreshed = await apiRequest<Student>(
        `/api/v1/students/${editingStudent.id}`
      );
      setEditingStudent(refreshed);
      setGName('');
      setGPhone('');
      setGEmail('');
      await loadData();
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Erro ao adicionar responsável.');
    }
  };

  const handleDeleteGuardian = async (guardianId: number) => {
    if (!editingStudent) return;
    await apiRequest(`/api/v1/students/guardians/${guardianId}`, {
      method: 'DELETE',
    });
    const refreshed = await apiRequest<Student>(
      `/api/v1/students/${editingStudent.id}`
    );
    setEditingStudent(refreshed);
    await loadData();
  };

  const handleToggleActive = async (st: Student) => {
    await apiRequest(`/api/v1/students/${st.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ is_active: !st.is_active }),
    });
    await loadData();
  };

  const handleCsvUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const formData = new FormData();
    formData.append('file', file);
    try {
      const res = await apiRequest<{
        created: number;
        updated: number;
        errors: string[];
      }>('/api/v1/students/import-csv', {
        method: 'POST',
        body: formData,
      });
      const errNote =
        res.errors.length > 0 ? ` (${res.errors.length} avisos: ${res.errors[0]})` : '';
      setMessage({
        type: 'ok',
        text: `Importação CSV concluída: ${res.created} criados, ${res.updated} atualizados.${errNote}`,
      });
      await loadData();
    } catch (err) {
      setMessage({
        type: 'err',
        text: err instanceof Error ? err.message : 'Falha na importação CSV.',
      });
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">
            Gestão de Alunos, Cartões & Responsáveis
          </h2>
          <p className="text-sm text-slate-500">
            Cadastre alunos, vincule cartões RFID 125 kHz (EM4100) com normalização automática ou importe planilhas CSV.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,text/csv"
            onChange={handleCsvUpload}
            className="hidden"
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50 shadow-sm"
          >
            <Upload className="h-4 w-4 text-ces-green" />
            Importar CSV em Lote
          </button>
          <button
            onClick={() => openCreateModal()}
            className="inline-flex items-center gap-2 rounded-xl bg-ces-green px-4 py-2.5 text-xs font-bold text-white hover:bg-ces-greenDark shadow-sm shadow-ces-green/20"
          >
            <Plus className="h-4 w-4" />
            Novo Aluno
          </button>
        </div>
      </div>

      {message && (
        <div
          className={`rounded-2xl px-4 py-3 text-xs font-semibold flex items-center justify-between border ${
            message.type === 'ok'
              ? 'bg-ces-greenLight border-ces-green/25 text-ces-greenDark'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          <div className="flex items-center gap-2">
            {message.type === 'ok' ? (
              <CheckCircle2 className="h-4 w-4 text-ces-green" />
            ) : (
              <AlertCircle className="h-4 w-4 text-rose-600" />
            )}
            <span>{message.text}</span>
          </div>
          <button onClick={() => setMessage(null)} className="font-bold">
            ✕
          </button>
        </div>
      )}

      {/* Barra de Captura Rápida de Cartões Recém-Lidos ainda sem vínculo */}
      {unknownCards.length > 0 && (
        <div className="bg-ces-amberLight border border-ces-amber/40 rounded-2xl p-4">
          <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-ces-amberDark mb-2">
            <Radio className="h-4 w-4 animate-pulse" />
            Cartões Recém-Lidos na Portaria (Sem Vínculo) — Clique para Cadastrar
          </div>
          <div className="flex flex-wrap gap-2">
            {unknownCards.map((u) => (
              <button
                key={u.id}
                onClick={() => openCreateModal(u.card_uid)}
                className="inline-flex items-center gap-2 rounded-xl bg-white border border-amber-300 px-3 py-1.5 text-xs font-bold text-slate-800 hover:border-ces-green hover:bg-ces-greenLight transition-colors shadow-2xs"
              >
                <CreditCard className="h-3.5 w-3.5 text-ces-amberDark" />
                <span className="font-mono">{u.card_uid}</span>
                <span className="text-[11px] text-slate-400">
                  ({formatTimeBR(u.last_seen_at)})
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Filtros */}
      <div className="bg-white rounded-2xl border border-slate-200/80 p-4 shadow-sm grid grid-cols-1 sm:grid-cols-4 gap-3">
        <div className="sm:col-span-2 relative">
          <Search className="h-4 w-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar por nome, matrícula ou UID do cartão (decimal ou hex)..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50/70 pl-10 pr-3.5 py-2 text-sm focus:bg-white focus:border-ces-green focus:outline-none"
          />
        </div>

        <select
          value={selectedClass}
          onChange={(e) => setSelectedClass(e.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2 text-sm focus:bg-white focus:border-ces-green focus:outline-none"
        >
          <option value="">Todas as Turmas</option>
          {classes.map((cls) => (
            <option key={cls} value={cls}>
              {cls}
            </option>
          ))}
        </select>

        <select
          value={statusFilter}
          onChange={(e) =>
            setStatusFilter(e.target.value as 'all' | 'active' | 'inactive')
          }
          className="rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2 text-sm focus:bg-white focus:border-ces-green focus:outline-none"
        >
          <option value="all">Todos os Status</option>
          <option value="active">Somente Ativos</option>
          <option value="inactive">Inativos</option>
        </select>
      </div>

      {/* Tabela de Alunos */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-500 border-b border-slate-100">
              <tr>
                <th className="py-3.5 px-4">Aluno</th>
                <th className="py-3.5 px-4">Turma</th>
                <th className="py-3.5 px-4">Cartão RFID (Canônico)</th>
                <th className="py-3.5 px-4">Responsáveis / Avisos</th>
                <th className="py-3.5 px-4">Status</th>
                <th className="py-3.5 px-4 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-xs text-slate-400">
                    Carregando cadastro de alunos...
                  </td>
                </tr>
              ) : students.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-xs text-slate-400">
                    Nenhum aluno encontrado com os filtros selecionados.
                  </td>
                </tr>
              ) : (
                students.map((st) => (
                  <tr key={st.id} className="hover:bg-slate-50/70">
                    <td className="py-3.5 px-4">
                      <p className="font-bold text-slate-900">{st.full_name}</p>
                      <p className="text-xs text-slate-500">
                        Matrícula: <span className="font-mono">{st.enrollment_code}</span>
                      </p>
                    </td>
                    <td className="py-3.5 px-4">
                      <span className="inline-block rounded-lg bg-ces-greenLight text-ces-greenDark px-2.5 py-1 text-xs font-bold">
                        {st.grade_class}
                      </span>
                    </td>
                    <td className="py-3.5 px-4">
                      {st.card_uid ? (
                        <span className="inline-flex items-center gap-1.5 font-mono text-xs font-bold bg-slate-100 text-slate-800 px-2.5 py-1 rounded-lg">
                          <CreditCard className="h-3.5 w-3.5 text-ces-green" />
                          {st.card_uid}
                        </span>
                      ) : (
                        <span className="text-xs text-amber-700 font-semibold">
                          Sem cartão vinculado
                        </span>
                      )}
                    </td>
                    <td className="py-3.5 px-4">
                      <div className="flex items-center gap-2">
                        {st.notify_guardians ? (
                          <span className="inline-flex items-center gap-1 text-xs font-bold text-emerald-700">
                            <Bell className="h-3.5 w-3.5" /> Ativo
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-xs text-slate-400">
                            <BellOff className="h-3.5 w-3.5" /> Desativado
                          </span>
                        )}
                        <span className="text-xs text-slate-500">
                          ({st.guardians.length} contato{st.guardians.length === 1 ? '' : 's'})
                        </span>
                      </div>
                    </td>
                    <td className="py-3.5 px-4">
                      <button
                        onClick={() => handleToggleActive(st)}
                        className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                          st.is_active
                            ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/20'
                            : 'bg-slate-100 text-slate-500'
                        }`}
                      >
                        {st.is_active ? 'Ativo' : 'Inativo'}
                      </button>
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <button
                        onClick={() => openEditModal(st)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-bold text-slate-700 hover:bg-ces-greenLight hover:text-ces-greenDark hover:border-ces-green/30 transition-colors"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                        Editar / Cartão
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Modal Completo de Aluno + Vínculo Rápido de Cartão + Responsáveis */}
      {showStudentModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
          <div className="bg-white rounded-3xl max-w-xl w-full p-6 shadow-2xl border border-slate-100 my-8">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-lg font-extrabold text-slate-900">
                {editingStudent ? 'Editar Aluno & Cartão RFID' : 'Cadastrar Novo Aluno'}
              </h3>
              <button
                onClick={() => setShowStudentModal(false)}
                className="text-slate-400 hover:text-slate-700 font-bold"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleSaveStudent} className="mt-4 space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                <div className="sm:col-span-2">
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Nome Completo do Aluno *
                  </label>
                  <input
                    type="text"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-ces-green focus:outline-none"
                    placeholder="Ex.: Ana Clara Ferreira"
                  />
                </div>

                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Matrícula / RA *
                  </label>
                  <input
                    type="text"
                    required
                    value={enrollmentCode}
                    onChange={(e) => setEnrollmentCode(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-mono focus:border-ces-green focus:outline-none"
                    placeholder="CES-2026-009"
                  />
                </div>

                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Turma / Série *
                  </label>
                  <input
                    type="text"
                    required
                    value={gradeClass}
                    onChange={(e) => setGradeClass(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-ces-green focus:outline-none"
                    placeholder="Ex.: 6º Ano A"
                  />
                </div>

                <div className="sm:col-span-2">
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-xs font-bold text-slate-700">
                      UID do Cartão RFID 125 kHz (EM4100 Decimal ou Hex)
                    </label>
                    <button
                      type="button"
                      onClick={refreshUnknownCards}
                      className="text-[11px] font-bold text-ces-green hover:underline inline-flex items-center gap-1"
                    >
                      <Radio className="h-3 w-3" />
                      Capturar último cartão lido na portaria
                    </button>
                  </div>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={cardUid}
                      onChange={(e) => setCardUid(e.target.value)}
                      className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-mono focus:border-ces-green focus:outline-none"
                      placeholder="Ex.: 0005432198 ou 00:52:E3:86"
                    />
                    {cardUid && (
                      <button
                        type="button"
                        onClick={() => setCardUid('')}
                        className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-bold text-slate-500 hover:bg-slate-50"
                      >
                        Desvincular
                      </button>
                    )}
                  </div>
                  {unknownCards.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] text-slate-500">Recém-lidos:</span>
                      {unknownCards.slice(0, 4).map((u) => (
                        <button
                          key={u.id}
                          type="button"
                          onClick={() => setCardUid(u.card_uid)}
                          className="rounded-md bg-ces-amberLight border border-amber-300 px-2 py-0.5 text-[11px] font-mono font-bold text-slate-800 hover:bg-ces-greenLight"
                        >
                          {u.card_uid}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex items-center gap-2.5">
                  <input
                    id="st-active"
                    type="checkbox"
                    checked={isActive}
                    onChange={(e) => setIsActive(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-ces-green focus:ring-ces-green"
                  />
                  <label htmlFor="st-active" className="text-xs font-bold text-slate-700">
                    Matrícula Ativa
                  </label>
                </div>

                <div className="flex items-center gap-2.5">
                  <input
                    id="st-notify"
                    type="checkbox"
                    checked={notifyGuardians}
                    onChange={(e) => setNotifyGuardians(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-ces-green focus:ring-ces-green"
                  />
                  <label htmlFor="st-notify" className="text-xs font-bold text-slate-700">
                    Notificar responsáveis via Webhook
                  </label>
                </div>
              </div>

              {/* Seção de Responsáveis */}
              <div className="pt-3 border-t border-slate-100">
                <h4 className="text-xs font-extrabold uppercase tracking-wider text-slate-500 mb-2">
                  Responsáveis Vinculados (Módulo Opcional de Avisos)
                </h4>

                {editingStudent && editingStudent.guardians.length > 0 && (
                  <div className="space-y-2 mb-3">
                    {editingStudent.guardians.map((g) => (
                      <div
                        key={g.id}
                        className="flex items-center justify-between rounded-xl bg-slate-50 border border-slate-200/70 px-3 py-2 text-xs"
                      >
                        <div>
                          <span className="font-bold text-slate-800">{g.full_name}</span>{' '}
                          <span className="text-slate-500">({g.relationship_type})</span>
                          <p className="text-slate-600 font-mono">{g.phone}</p>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleDeleteGuardian(g.id)}
                          className="p-1.5 text-rose-600 hover:bg-rose-50 rounded-lg"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <input
                    type="text"
                    value={gName}
                    onChange={(e) => setGName(e.target.value)}
                    placeholder="Nome do responsável"
                    className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
                  />
                  <input
                    type="text"
                    value={gPhone}
                    onChange={(e) => setGPhone(e.target.value)}
                    placeholder="WhatsApp (37) 99999-0000"
                    className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
                  />
                  {editingStudent ? (
                    <button
                      type="button"
                      onClick={handleAddGuardianToExisting}
                      className="inline-flex items-center justify-center gap-1 rounded-xl bg-slate-100 px-3 py-2 text-xs font-bold text-slate-700 hover:bg-ces-greenLight hover:text-ces-greenDark"
                    >
                      <UserPlus className="h-3.5 w-3.5" />
                      Adicionar Contato
                    </button>
                  ) : (
                    <input
                      type="text"
                      value={gRel}
                      onChange={(e) => setGRel(e.target.value)}
                      placeholder="Parentesco (Mãe/Pai)"
                      className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
                    />
                  )}
                </div>
              </div>

              <div className="flex justify-end gap-2.5 pt-3 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowStudentModal(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2.5 text-xs font-bold text-slate-600 hover:bg-slate-50"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-ces-green px-5 py-2.5 text-xs font-bold text-white hover:bg-ces-greenDark shadow-sm"
                >
                  Salvar Cadastro
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
