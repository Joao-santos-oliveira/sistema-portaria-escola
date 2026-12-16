import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Plus,
  Search,
  Upload,
  CreditCard,
  ChevronDown,
  ChevronRight,
  Radio,
  Trash2,
  X,
} from 'lucide-react';
import { apiRequest, formatTimeBR } from '../lib/api';
import {
  ALL_STANDARD_CLASSES,
  SCHOOL_STAGES,
  StageId,
  getPedagogicalOrder,
  inferStageForClass,
} from '../lib/schoolClasses';
import { Student, UnknownCardRead } from '../types';

export function StudentsPage() {
  const [students, setStudents] = useState<Student[]>([]);
  const [unknownCards, setUnknownCards] = useState<UnknownCardRead[]>([]);
  const [selectedStage, setSelectedStage] = useState<StageId>('ALL');
  const [search, setSearch] = useState('');
  const [hideEmptyClasses, setHideEmptyClasses] = useState(false);
  const [collapsedClasses, setCollapsedClasses] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<string | null>(null);

  // Modal de Criação / Edição de Aluno
  const [editingStudent, setEditingStudent] = useState<Student | null>(null);
  const [showModal, setShowModal] = useState(false);
  const [fullName, setFullName] = useState('');
  const [enrollmentCode, setEnrollmentCode] = useState('');
  const [gradeClass, setGradeClass] = useState('1º Ano EF');
  const [customClassMode, setCustomClassMode] = useState(false);
  const [cardUid, setCardUid] = useState('');
  const [isActive, setIsActive] = useState(true);
  const [notifyGuardians, setNotifyGuardians] = useState(false);

  // Campos de responsável
  const [gName, setGName] = useState('');
  const [gRel, setGRel] = useState('Responsável');
  const [gPhone, setGPhone] = useState('');

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const showMessage = (msg: string) => {
    setToast(msg);
    setTimeout(() => {
      setToast((c) => (c === msg ? null : c));
    }, 4500);
  };

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [stList, unkList] = await Promise.all([
        apiRequest<Student[]>('/api/v1/students'),
        apiRequest<UnknownCardRead[]>('/api/v1/students/unknown-cards'),
      ]);
      setStudents(stList);
      setUnknownCards(unkList);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Agrupar todas as turmas (padrão Ed. Infantil -> 3º EM + quaisquer subturmas existentes no banco)
  const groupedStages = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filteredStudents = students.filter((st) => {
      if (!q) return true;
      return (
        st.full_name.toLowerCase().includes(q) ||
        st.enrollment_code.toLowerCase().includes(q) ||
        (st.card_uid || '').toLowerCase().includes(q) ||
        st.grade_class.toLowerCase().includes(q)
      );
    });

    // Mapear alunos por nome exato de turma
    const byClass = new Map<string, Student[]>();
    for (const cls of ALL_STANDARD_CLASSES) {
      byClass.set(cls, []);
    }
    for (const st of filteredStudents) {
      const key = st.grade_class.trim();
      if (!byClass.has(key)) {
        byClass.set(key, []);
      }
      byClass.get(key)!.push(st);
    }

    return SCHOOL_STAGES.filter(
      (stage) => selectedStage === 'ALL' || stage.id === selectedStage
    ).map((stage) => {
      const stageClassNames = Array.from(byClass.keys())
        .filter((clsName) => inferStageForClass(clsName) === stage.id)
        .sort((a, b) => {
          const diff = getPedagogicalOrder(a) - getPedagogicalOrder(b);
          return diff !== 0 ? diff : a.localeCompare(b);
        });

      const classBlocks = stageClassNames
        .map((clsName) => ({
          className: clsName,
          students: byClass.get(clsName) || [],
        }))
        .filter((blk) => {
          if (q) return blk.students.length > 0;
          if (hideEmptyClasses) return blk.students.length > 0;
          return true;
        });

      const totalStudentsInStage = classBlocks.reduce(
        (acc, b) => acc + b.students.length,
        0
      );

      return {
        ...stage,
        classBlocks,
        totalStudentsInStage,
      };
    });
  }, [students, search, selectedStage, hideEmptyClasses]);

  const toggleClassCollapse = (clsName: string) => {
    setCollapsedClasses((prev) => ({
      ...prev,
      [clsName]: !prev[clsName],
    }));
  };

  const openCreateModal = (prefillClass = '1º Ano EF', prefillUid = '') => {
    setEditingStudent(null);
    setFullName('');
    setEnrollmentCode(
      `CES-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 899)}`
    );
    const isStd = ALL_STANDARD_CLASSES.includes(prefillClass);
    setCustomClassMode(!isStd);
    setGradeClass(prefillClass);
    setCardUid(prefillUid);
    setIsActive(true);
    setNotifyGuardians(false);
    setGName('');
    setGPhone('');
    setGRel('Responsável');
    setShowModal(true);
  };

  const openEditModal = (st: Student) => {
    setEditingStudent(st);
    setFullName(st.full_name);
    setEnrollmentCode(st.enrollment_code);
    const isStd = ALL_STANDARD_CLASSES.includes(st.grade_class);
    setCustomClassMode(!isStd);
    setGradeClass(st.grade_class);
    setCardUid(st.card_uid || '');
    setIsActive(st.is_active);
    setNotifyGuardians(st.notify_guardians);
    setGName('');
    setGPhone('');
    setShowModal(true);
  };

  const refreshLatestCard = async () => {
    const unk = await apiRequest<UnknownCardRead[]>(
      '/api/v1/students/unknown-cards'
    );
    setUnknownCards(unk);
    if (unk.length > 0) {
      setCardUid(unk[0].card_uid);
    } else {
      showMessage('Nenhum cartão novo aguardando vínculo no momento.');
    }
  };

  const handleSaveStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingStudent) {
        await apiRequest<Student>(`/api/v1/students/${editingStudent.id}`, {
          method: 'PATCH',
          body: JSON.stringify({
            full_name: fullName,
            enrollment_code: enrollmentCode,
            grade_class: gradeClass,
            card_uid: cardUid.trim() || null,
            clear_card: !cardUid.trim(),
            is_active: isActive,
            notify_guardians: notifyGuardians,
          }),
        });
        showMessage(`Dados de ${fullName} atualizados.`);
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
              receive_notifications: true,
            }),
          });
        }
        showMessage(`${created.full_name} cadastrado(a) em ${created.grade_class}.`);
      }
      setShowModal(false);
      await loadData();
    } catch (err) {
      showMessage(err instanceof Error ? err.message : 'Erro ao salvar aluno.');
    }
  };

  const handleAddGuardian = async () => {
    if (!editingStudent || !gName.trim() || !gPhone.trim()) return;
    await apiRequest('/api/v1/students/guardians', {
      method: 'POST',
      body: JSON.stringify({
        student_id: editingStudent.id,
        full_name: gName.trim(),
        relationship_type: gRel,
        phone: gPhone.trim(),
        receive_notifications: true,
      }),
    });
    const refreshed = await apiRequest<Student>(
      `/api/v1/students/${editingStudent.id}`
    );
    setEditingStudent(refreshed);
    setGName('');
    setGPhone('');
    await loadData();
  };

  const handleRemoveGuardian = async (guardianId: number) => {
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
      showMessage(
        `CSV importado: ${res.created} criados, ${res.updated} atualizados.`
      );
      await loadData();
    } catch (err) {
      showMessage(err instanceof Error ? err.message : 'Falha ao importar CSV.');
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const totalWithCard = students.filter((s) => Boolean(s.card_uid)).length;

  return (
    <div className="space-y-8">
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 rounded-xl bg-slate-900 text-white px-4 py-2.5 text-xs font-medium shadow-lg flex items-center gap-3">
          <span>{toast}</span>
          <button
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Cabeçalho Minimalista */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <p className="text-xs font-medium text-slate-500">
            {students.length} matriculados • {totalWithCard} com cartão RFID vinculado
          </p>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
            Alunos & Cartões por Turma
          </h1>
        </div>

        <div className="flex items-center gap-2.5">
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,text/csv"
            onChange={handleCsvUpload}
            className="hidden"
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 transition-colors"
          >
            <Upload className="h-3.5 w-3.5" />
            Importar CSV
          </button>
          <button
            onClick={() => openCreateModal('1º Ano EF')}
            className="inline-flex items-center gap-1.5 rounded-xl bg-ces-green px-4 py-2.5 text-xs font-semibold text-white hover:bg-ces-greenDark transition-colors"
          >
            <Plus className="h-4 w-4" />
            Novo Aluno
          </button>
        </div>
      </div>

      {/* Aviso sutil de cartões recém-lidos aguardando associação */}
      {unknownCards.length > 0 && (
        <div className="rounded-2xl bg-amber-50/70 border border-amber-200/70 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 text-amber-900">
            <Radio className="h-3.5 w-3.5 text-amber-600" />
            <span>Cartões recém-lidos sem aluno:</span>
            <div className="flex flex-wrap gap-1.5">
              {unknownCards.slice(0, 5).map((u) => (
                <button
                  key={u.id}
                  onClick={() => openCreateModal('1º Ano EF', u.card_uid)}
                  className="rounded-lg bg-white border border-amber-200 px-2.5 py-1 font-mono font-semibold text-slate-800 hover:border-slate-400 transition-colors"
                >
                  {u.card_uid}{' '}
                  <span className="font-sans font-normal text-slate-400">
                    ({formatTimeBR(u.last_seen_at).slice(0, 5)})
                  </span>
                </button>
              ))}
            </div>
          </div>
          <span className="text-[11px] text-amber-800">
            Clique em um código para cadastrar
          </span>
        </div>
      )}

      {/* Navegação por Segmentos (Ed. Infantil -> 3º EM) + Busca */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="inline-flex flex-wrap rounded-xl bg-slate-100/90 p-1 gap-0.5 self-start">
          {(
            [
              { id: 'ALL', label: 'Todas as Turmas' },
              { id: 'INFANTIL', label: 'Ed. Infantil' },
              { id: 'FUND_I', label: 'Fundamental I' },
              { id: 'FUND_II', label: 'Fundamental II' },
              { id: 'MEDIO', label: 'Ensino Médio' },
            ] as { id: StageId; label: string }[]
          ).map((tab) => (
            <button
              key={tab.id}
              onClick={() => setSelectedStage(tab.id)}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-all ${
                selectedStage === tab.id
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-500 hover:text-slate-900'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-3">
          <label className="inline-flex items-center gap-1.5 text-xs text-slate-500 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={hideEmptyClasses}
              onChange={(e) => setHideEmptyClasses(e.target.checked)}
              className="rounded border-slate-300 text-ces-green focus:ring-ces-green"
            />
            Ocultar turmas vazias
          </label>

          <div className="relative flex-1 sm:w-64">
            <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar nome, matrícula ou UID..."
              className="w-full rounded-xl bg-white border border-slate-200 pl-9 pr-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-400 focus:outline-none"
            />
          </div>
        </div>
      </div>

      {/* Lista Separada por Segmento e por Turma (Ed. Infantil até 3º EM) */}
      {loading ? (
        <p className="py-16 text-center text-sm text-slate-400">
          Carregando turmas e alunos...
        </p>
      ) : (
        <div className="space-y-8">
          {groupedStages.map((stage) => (
            <section key={stage.id} className="space-y-3">
              {/* Cabeçalho do Segmento */}
              <div className="flex items-center justify-between px-1">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  {stage.label}
                </h2>
                <span className="text-xs text-slate-400">
                  {stage.totalStudentsInStage} aluno
                  {stage.totalStudentsInStage === 1 ? '' : 's'}
                </span>
              </div>

              {stage.classBlocks.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-200 px-5 py-4 text-xs text-slate-400">
                  Nenhum aluno encontrado neste segmento.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {stage.classBlocks.map(({ className, students: clsStudents }) => {
                    const hasStudents = clsStudents.length > 0;
                    // Turmas vazias ficam recolhidas por padrão; turmas com alunos ficam abertas
                    const isCollapsed =
                      collapsedClasses[className] !== undefined
                        ? collapsedClasses[className]
                        : !hasStudents;
                    const cardsCount = clsStudents.filter((s) =>
                      Boolean(s.card_uid)
                    ).length;

                    return (
                      <div
                        key={className}
                        className="bg-white rounded-2xl border border-slate-200/80 overflow-hidden"
                      >
                        {/* Barra da Turma */}
                        <div className="px-5 py-3.5 flex items-center justify-between gap-4 hover:bg-slate-50/60 transition-colors">
                          <button
                            type="button"
                            onClick={() => toggleClassCollapse(className)}
                            className="flex items-center gap-3 text-left flex-1 min-w-0"
                          >
                            {isCollapsed ? (
                              <ChevronRight className="h-4 w-4 text-slate-400 shrink-0" />
                            ) : (
                              <ChevronDown className="h-4 w-4 text-slate-400 shrink-0" />
                            )}
                            <span className="text-sm font-semibold text-slate-900">
                              {className}
                            </span>
                            <span className="text-xs text-slate-400">
                              {hasStudents
                                ? `${clsStudents.length} aluno${
                                    clsStudents.length === 1 ? '' : 's'
                                  } • ${cardsCount} cartão${
                                    cardsCount === 1 ? '' : 'ões'
                                  }`
                                : 'Sem alunos cadastrados'}
                            </span>
                          </button>

                          <button
                            type="button"
                            onClick={() => openCreateModal(className)}
                            className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium text-slate-500 hover:text-ces-green hover:bg-ces-greenLight/60 transition-colors shrink-0"
                          >
                            <Plus className="h-3.5 w-3.5" />
                            Adicionar
                          </button>
                        </div>

                        {/* Alunos da Turma */}
                        {!isCollapsed && (
                          <div className="border-t border-slate-100">
                            {clsStudents.length === 0 ? (
                              <div className="px-5 py-5 flex items-center justify-between text-xs text-slate-400">
                                <span>
                                  Nenhum aluno matriculado em {className} ainda.
                                </span>
                                <button
                                  onClick={() => openCreateModal(className)}
                                  className="font-semibold text-ces-green hover:underline"
                                >
                                  + Cadastrar primeiro aluno em {className}
                                </button>
                              </div>
                            ) : (
                              <div className="divide-y divide-slate-100">
                                {clsStudents.map((st) => (
                                  <div
                                    key={st.id}
                                    className="px-5 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-slate-50/50"
                                  >
                                    <div className="min-w-0">
                                      <div className="flex items-center gap-2">
                                        <span
                                          className={`text-sm font-medium ${
                                            st.is_active
                                              ? 'text-slate-900'
                                              : 'text-slate-400 line-through'
                                          }`}
                                        >
                                          {st.full_name}
                                        </span>
                                        {!st.is_active && (
                                          <span className="text-[11px] text-slate-400">
                                            (inativo)
                                          </span>
                                        )}
                                      </div>
                                      <p className="text-xs text-slate-400">
                                        Matrícula {st.enrollment_code}
                                        {st.guardians.length > 0 &&
                                          ` • ${st.guardians[0].full_name} (${st.guardians[0].phone})`}
                                      </p>
                                    </div>

                                    <div className="flex items-center gap-3 shrink-0">
                                      {st.card_uid ? (
                                        <span className="inline-flex items-center gap-1.5 rounded-lg bg-slate-100 px-2.5 py-1 font-mono text-xs font-medium text-slate-700">
                                          <CreditCard className="h-3 w-3 text-ces-green" />
                                          {st.card_uid}
                                        </span>
                                      ) : (
                                        <span className="text-xs text-amber-600 font-medium">
                                          Sem cartão
                                        </span>
                                      )}

                                      <button
                                        onClick={() => openEditModal(st)}
                                        className="rounded-lg border border-slate-200 px-3 py-1 text-xs font-medium text-slate-600 hover:border-slate-300 hover:text-slate-900 transition-colors"
                                      >
                                        Editar
                                      </button>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          ))}
        </div>
      )}

      {/* Modal Minimalista: Criar / Editar Aluno & Cartão */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl border border-slate-100 my-8">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-900">
                {editingStudent ? 'Editar aluno e cartão' : 'Novo aluno'}
              </h3>
              <button
                onClick={() => setShowModal(false)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSaveStudent} className="mt-5 space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Nome completo
                </label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-slate-400 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Matrícula
                  </label>
                  <input
                    type="text"
                    required
                    value={enrollmentCode}
                    onChange={(e) => setEnrollmentCode(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-mono focus:border-slate-400 focus:outline-none"
                  />
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-xs font-medium text-slate-600">
                      Turma (Ed. Infantil ao 3º EM)
                    </label>
                    <button
                      type="button"
                      onClick={() => setCustomClassMode((v) => !v)}
                      className="text-[11px] text-slate-400 hover:text-slate-700"
                    >
                      {customClassMode ? 'Usar lista padrão' : 'Subturma (A/B)'}
                    </button>
                  </div>

                  {customClassMode ? (
                    <input
                      type="text"
                      required
                      value={gradeClass}
                      onChange={(e) => setGradeClass(e.target.value)}
                      placeholder="Ex.: 1º Ano EM B"
                      className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-slate-400 focus:outline-none"
                    />
                  ) : (
                    <select
                      value={gradeClass}
                      onChange={(e) => setGradeClass(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white focus:border-slate-400 focus:outline-none"
                    >
                      {SCHOOL_STAGES.map((stage) => (
                        <optgroup key={stage.id} label={stage.label}>
                          {stage.classes.map((cls) => (
                            <option key={cls} value={cls}>
                              {cls}
                            </option>
                          ))}
                        </optgroup>
                      ))}
                    </select>
                  )}
                </div>
              </div>

              {/* Cartão RFID */}
              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="block text-xs font-medium text-slate-600">
                    Cartão RFID 125 kHz (opcional)
                  </label>
                  <button
                    type="button"
                    onClick={refreshLatestCard}
                    className="text-xs font-medium text-ces-green hover:underline"
                  >
                    Usar último cartão lido na portaria
                  </button>
                </div>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={cardUid}
                    onChange={(e) => setCardUid(e.target.value)}
                    placeholder="Ex.: 0005432198 ou 00:52:E3:86"
                    className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-mono focus:border-slate-400 focus:outline-none"
                  />
                  {cardUid && (
                    <button
                      type="button"
                      onClick={() => setCardUid('')}
                      className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-500 hover:bg-slate-50"
                    >
                      Limpar
                    </button>
                  )}
                </div>
              </div>

              {/* Switches simples */}
              <div className="flex flex-wrap items-center gap-6 pt-1">
                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={isActive}
                    onChange={(e) => setIsActive(e.target.checked)}
                    className="rounded border-slate-300 text-ces-green focus:ring-ces-green"
                  />
                  Matrícula ativa
                </label>

                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={notifyGuardians}
                    onChange={(e) => setNotifyGuardians(e.target.checked)}
                    className="rounded border-slate-300 text-ces-green focus:ring-ces-green"
                  />
                  Notificar responsável via Webhook
                </label>
              </div>

              {/* Responsáveis */}
              <div className="pt-3 border-t border-slate-100 space-y-2.5">
                <p className="text-xs font-medium text-slate-500">
                  Responsável (opcional)
                </p>

                {editingStudent && editingStudent.guardians.length > 0 && (
                  <div className="space-y-1.5">
                    {editingStudent.guardians.map((g) => (
                      <div
                        key={g.id}
                        className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2 text-xs"
                      >
                        <span className="text-slate-700">
                          <strong>{g.full_name}</strong> • {g.phone}
                        </span>
                        <button
                          type="button"
                          onClick={() => handleRemoveGuardian(g.id)}
                          className="text-slate-400 hover:text-rose-600"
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
                    className="rounded-xl border border-slate-200 px-3 py-2 text-xs focus:border-slate-400 focus:outline-none"
                  />
                  <input
                    type="text"
                    value={gPhone}
                    onChange={(e) => setGPhone(e.target.value)}
                    placeholder="(37) 99999-0000"
                    className="rounded-xl border border-slate-200 px-3 py-2 text-xs focus:border-slate-400 focus:outline-none"
                  />
                  {editingStudent ? (
                    <button
                      type="button"
                      onClick={handleAddGuardian}
                      className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      + Adicionar contato
                    </button>
                  ) : (
                    <input
                      type="text"
                      value={gRel}
                      onChange={(e) => setGRel(e.target.value)}
                      placeholder="Parentesco"
                      className="rounded-xl border border-slate-200 px-3 py-2 text-xs focus:border-slate-400 focus:outline-none"
                    />
                  )}
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-4 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-ces-green px-5 py-2 text-xs font-semibold text-white hover:bg-ces-greenDark"
                >
                  Salvar
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
