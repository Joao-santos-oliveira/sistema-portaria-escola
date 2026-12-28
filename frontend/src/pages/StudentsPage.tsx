import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Plus,
  Search,
  Upload,
  CreditCard,
  Folder,
  FolderOpen,
  ArrowLeft,
  Radio,
  Trash2,
  X,
  Users,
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

const STAGE_FOLDER_THEME: Record<
  Exclude<StageId, 'ALL'>,
  {
    iconBg: string;
    iconColor: string;
    tabAccent: string;
    badgeBg: string;
  }
> = {
  INFANTIL: {
    iconBg: 'bg-amber-50',
    iconColor: 'text-amber-500',
    tabAccent: 'bg-amber-400/70',
    badgeBg: 'bg-amber-50 text-amber-800',
  },
  FUND_I: {
    iconBg: 'bg-emerald-50',
    iconColor: 'text-ces-green',
    tabAccent: 'bg-ces-green/75',
    badgeBg: 'bg-emerald-50 text-emerald-800',
  },
  FUND_II: {
    iconBg: 'bg-sky-50',
    iconColor: 'text-sky-600',
    tabAccent: 'bg-sky-500/75',
    badgeBg: 'bg-sky-50 text-sky-800',
  },
  MEDIO: {
    iconBg: 'bg-indigo-50',
    iconColor: 'text-indigo-600',
    tabAccent: 'bg-indigo-500/75',
    badgeBg: 'bg-indigo-50 text-indigo-800',
  },
};

export function StudentsPage() {
  const [students, setStudents] = useState<Student[]>([]);
  const [unknownCards, setUnknownCards] = useState<UnknownCardRead[]>([]);
  const [selectedStage, setSelectedStage] = useState<StageId>('ALL');
  const [openedFolderClass, setOpenedFolderClass] = useState<string | null>(null);
  const [search, setSearch] = useState('');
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

  // Responsável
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

  const { stagesWithFolders, allStudentsByClass } = useMemo(() => {
    const byClass = new Map<string, Student[]>();
    for (const cls of ALL_STANDARD_CLASSES) {
      byClass.set(cls, []);
    }
    for (const st of students) {
      const key = st.grade_class.trim();
      if (!byClass.has(key)) {
        byClass.set(key, []);
      }
      byClass.get(key)!.push(st);
    }

    const stages = SCHOOL_STAGES.filter(
      (st) => selectedStage === 'ALL' || st.id === selectedStage
    ).map((stage) => {
      const classNames = Array.from(byClass.keys())
        .filter((clsName) => inferStageForClass(clsName) === stage.id)
        .sort((a, b) => {
          const diff = getPedagogicalOrder(a) - getPedagogicalOrder(b);
          return diff !== 0 ? diff : a.localeCompare(b);
        });

      const folders = classNames.map((clsName) => {
        const list = byClass.get(clsName) || [];
        const cardsLinked = list.filter((s) => Boolean(s.card_uid)).length;
        return {
          className: clsName,
          students: list,
          totalCount: list.length,
          cardsLinked,
        };
      });

      const stageTotalStudents = folders.reduce((acc, f) => acc + f.totalCount, 0);

      return {
        ...stage,
        folders,
        stageTotalStudents,
      };
    });

    return { stagesWithFolders: stages, allStudentsByClass: byClass };
  }, [students, selectedStage]);

  const globalSearchMatches = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return [];
    return students.filter(
      (st) =>
        st.full_name.toLowerCase().includes(q) ||
        st.enrollment_code.toLowerCase().includes(q) ||
        (st.card_uid || '').toLowerCase().includes(q) ||
        st.grade_class.toLowerCase().includes(q)
    );
  }, [students, search]);

  const openedFolderStudents = useMemo(() => {
    if (!openedFolderClass) return [];
    const list = allStudentsByClass.get(openedFolderClass) || [];
    const q = search.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (st) =>
        st.full_name.toLowerCase().includes(q) ||
        st.enrollment_code.toLowerCase().includes(q) ||
        (st.card_uid || '').toLowerCase().includes(q)
    );
  }, [openedFolderClass, allStudentsByClass, search]);

  const openCreateModal = (prefillClass?: string, prefillUid = '') => {
    const targetCls = prefillClass || openedFolderClass || '1º Ano EF';
    setEditingStudent(null);
    setFullName('');
    setEnrollmentCode(
      `CES-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 899)}`
    );
    const isStd = ALL_STANDARD_CLASSES.includes(targetCls);
    setCustomClassMode(!isStd);
    setGradeClass(targetCls);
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
        showMessage(`${created.full_name} salvo na pasta ${created.grade_class}.`);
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
    <div className="space-y-5 sm:space-y-8">
      {toast && (
        <div className="fixed bottom-20 md:bottom-5 left-4 right-4 sm:left-auto sm:right-5 z-50 rounded-xl bg-slate-900 text-white px-4 py-3 text-xs font-medium shadow-xl flex items-center justify-between gap-3">
          <span>{toast}</span>
          <button
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-white p-0.5"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Cabeçalho */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3.5 sm:gap-4">
        <div>
          <p className="text-xs font-medium text-slate-500">
            {students.length} matriculados • {totalWithCard} com cartão RFID vinculado
          </p>
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 mt-1">
            Pastas de Turmas & Cartões
          </h1>
        </div>

        <div className="grid grid-cols-2 sm:flex items-center gap-2 sm:gap-2.5 w-full sm:w-auto">
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,text/csv"
            onChange={handleCsvUpload}
            className="hidden"
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            className="min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 transition-colors touch-manipulation"
          >
            <Upload className="h-3.5 w-3.5 shrink-0" />
            <span>Importar CSV</span>
          </button>
          <button
            onClick={() => openCreateModal()}
            className="min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl bg-ces-green px-4 py-2.5 text-xs font-bold text-white hover:bg-ces-greenDark transition-colors touch-manipulation"
          >
            <Plus className="h-4 w-4 shrink-0" />
            <span>Novo Aluno</span>
          </button>
        </div>
      </div>

      {/* Aviso de cartões recém-lidos aguardando vínculo */}
      {unknownCards.length > 0 && (
        <div className="rounded-2xl bg-amber-50/80 border border-amber-200/80 p-3.5 sm:px-4 sm:py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 text-xs">
          <div className="space-y-2 sm:space-y-0 sm:flex sm:flex-wrap sm:items-center sm:gap-2 text-amber-900">
            <div className="flex items-center gap-2 font-semibold">
              <Radio className="h-3.5 w-3.5 text-amber-600 shrink-0" />
              <span>Cartões recém-lidos sem aluno:</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {unknownCards.slice(0, 5).map((u) => (
                <button
                  key={u.id}
                  onClick={() => openCreateModal(undefined, u.card_uid)}
                  className="min-h-[34px] sm:min-h-0 rounded-xl sm:rounded-lg bg-white border border-amber-200 px-2.5 py-1 font-mono font-semibold text-slate-800 hover:border-slate-400 active:bg-amber-100 transition-colors touch-manipulation"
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
            Toque no código para vincular
          </span>
        </div>
      )}

      {/* =================================================================== */}
      {/* MODO 1: DENTRO DE UMA PASTA DE TURMA ABERTA                         */}
      {/* =================================================================== */}
      {openedFolderClass ? (
        <div className="space-y-4 sm:space-y-5">
          {/* Breadcrumb + Busca dentro da pasta */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white rounded-2xl border border-slate-200/80 p-3.5 sm:p-4">
            <div className="flex items-center gap-3">
              <button
                onClick={() => {
                  setOpenedFolderClass(null);
                  setSearch('');
                }}
                className="min-h-[38px] sm:min-h-0 inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 active:bg-slate-100 transition-colors touch-manipulation"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Pastas
              </button>
              <div className="flex items-center gap-2 min-w-0">
                <FolderOpen className="h-5 w-5 text-ces-green shrink-0" />
                <div className="min-w-0">
                  <h2 className="text-base font-bold text-slate-900 leading-none truncate">
                    {openedFolderClass}
                  </h2>
                  <p className="text-[11px] text-slate-400 mt-0.5 truncate">
                    {
                      SCHOOL_STAGES.find(
                        (s) => s.id === inferStageForClass(openedFolderClass)
                      )?.label
                    }
                  </p>
                </div>
              </div>
            </div>

            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 sm:gap-2.5">
              <div className="relative flex-1 sm:w-56">
                <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder={`Buscar em ${openedFolderClass}...`}
                  className="w-full min-h-[40px] sm:min-h-0 rounded-xl bg-slate-50 border border-slate-200 pl-9 pr-3 py-2 sm:py-1.5 text-base sm:text-xs focus:bg-white focus:border-slate-400 focus:outline-none"
                />
              </div>
              <button
                onClick={() => openCreateModal(openedFolderClass)}
                className="min-h-[40px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl bg-ces-green px-3.5 py-2 text-xs font-bold text-white hover:bg-ces-greenDark shrink-0 touch-manipulation"
              >
                <Plus className="h-3.5 w-3.5" />
                Adicionar à turma
              </button>
            </div>
          </div>

          {/* Lista de Alunos da Pasta */}
          <div className="bg-white rounded-2xl border border-slate-200/80 overflow-hidden">
            {openedFolderStudents.length === 0 ? (
              <div className="py-14 px-4 text-center">
                <FolderOpen className="h-9 w-9 text-slate-300 mx-auto mb-2" />
                <p className="text-sm font-medium text-slate-600">
                  Esta pasta ainda não possui alunos cadastrados.
                </p>
                <button
                  onClick={() => openCreateModal(openedFolderClass)}
                  className="mt-3 min-h-[42px] inline-flex items-center gap-1.5 rounded-xl bg-ces-green px-4 py-2 text-xs font-bold text-white hover:bg-ces-greenDark"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Cadastrar primeiro aluno em {openedFolderClass}
                </button>
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {openedFolderStudents.map((st) => (
                  <div
                    key={st.id}
                    className="p-4 sm:px-5 sm:py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-slate-50/60 transition-colors"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span
                          className={`text-sm font-bold sm:font-semibold ${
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
                      <p className="text-xs text-slate-400 mt-0.5 break-words">
                        Matrícula <span className="font-mono">{st.enrollment_code}</span>
                        {st.guardians.length > 0 &&
                          ` • Resp.: ${st.guardians[0].full_name} (${st.guardians[0].phone})`}
                      </p>
                    </div>

                    <div className="flex items-center justify-between sm:justify-end gap-3 shrink-0 pt-1 sm:pt-0 border-t sm:border-t-0 border-slate-100">
                      {st.card_uid ? (
                        <span className="inline-flex items-center gap-1.5 rounded-lg bg-slate-100 px-2.5 py-1 font-mono text-xs font-medium text-slate-700">
                          <CreditCard className="h-3.5 w-3.5 text-ces-green" />
                          {st.card_uid}
                        </span>
                      ) : (
                        <span className="text-xs text-amber-600 font-semibold">
                          Sem cartão RFID
                        </span>
                      )}

                      <button
                        onClick={() => openEditModal(st)}
                        className="min-h-[36px] sm:min-h-0 rounded-xl sm:rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:border-slate-300 active:bg-slate-100 transition-colors touch-manipulation"
                      >
                        Editar / Cartão
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : (
        /* ================================================================= */
        /* MODO 2: VISÃO DE BLOCOS / PASTAS POR SEGMENTO                     */
        /* ================================================================= */
        <>
          {/* Filtro por Segmento (scroll horizontal suave no mobile) + Busca Global */}
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
            <div className="flex overflow-x-auto no-scrollbar rounded-xl bg-slate-100/90 p-1 gap-1 w-full lg:w-auto">
              {(
                [
                  { id: 'ALL', label: 'Todos' },
                  { id: 'INFANTIL', label: 'Ed. Infantil' },
                  { id: 'FUND_I', label: 'Fund. I' },
                  { id: 'FUND_II', label: 'Fund. II' },
                  { id: 'MEDIO', label: 'Ensino Médio' },
                ] as { id: StageId; label: string }[]
              ).map((tab) => (
                <button
                  key={tab.id}
                  onClick={() => setSelectedStage(tab.id)}
                  className={`shrink-0 rounded-lg px-3.5 py-2 sm:py-1.5 text-xs font-semibold transition-all whitespace-nowrap touch-manipulation ${
                    selectedStage === tab.id
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-500 hover:text-slate-900'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="relative w-full lg:w-72">
              <Search className="h-4 w-4 sm:h-3.5 sm:w-3.5 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Pesquisar aluno em todas as pastas..."
                className="w-full min-h-[42px] sm:min-h-0 rounded-xl bg-white border border-slate-200 pl-9 pr-8 py-2 text-base sm:text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-400 focus:outline-none"
              />
              {search && (
                <button
                  onClick={() => setSearch('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 p-1"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>

          {search.trim() !== '' ? (
            <div className="bg-white rounded-2xl border border-slate-200/80 overflow-hidden">
              <div className="px-4 sm:px-5 py-3 border-b border-slate-100 text-xs text-slate-500">
                {globalSearchMatches.length} resultado(s) para "{search}"
              </div>
              {globalSearchMatches.length === 0 ? (
                <p className="py-12 text-center text-sm text-slate-400">
                  Nenhum aluno encontrado.
                </p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {globalSearchMatches.map((st) => (
                    <div
                      key={st.id}
                      className="p-4 sm:px-5 sm:py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 sm:gap-4 hover:bg-slate-50/60"
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-bold sm:font-semibold text-slate-900">
                          {st.full_name}
                        </p>
                        <p className="text-xs text-slate-400 mt-0.5">
                          Pasta:{' '}
                          <button
                            onClick={() => {
                              setOpenedFolderClass(st.grade_class);
                              setSearch('');
                            }}
                            className="font-semibold text-ces-green hover:underline"
                          >
                            {st.grade_class}
                          </button>{' '}
                          • Matrícula {st.enrollment_code}
                        </p>
                      </div>
                      <div className="flex items-center justify-between sm:justify-end gap-3 pt-1 sm:pt-0">
                        <span className="font-mono text-xs text-slate-500">
                          {st.card_uid || 'Sem cartão'}
                        </span>
                        <button
                          onClick={() => openEditModal(st)}
                          className="min-h-[36px] sm:min-h-0 rounded-xl sm:rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 touch-manipulation"
                        >
                          Editar
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : loading ? (
            <p className="py-16 text-center text-sm text-slate-400">
              Carregando pastas escolares...
            </p>
          ) : (
            /* GRID DE BLOCOS EM ESTILO DE PASTAS (2 colunas no celular, 4 no desktop) */
            <div className="space-y-7 sm:space-y-9">
              {stagesWithFolders.map((stage) => {
                const theme = STAGE_FOLDER_THEME[stage.id];
                return (
                  <section key={stage.id} className="space-y-3">
                    <div className="flex items-center justify-between px-1">
                      <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                        {stage.label}
                      </h2>
                      <span className="text-xs text-slate-400">
                        {stage.stageTotalStudents} aluno
                        {stage.stageTotalStudents === 1 ? '' : 's'}
                      </span>
                    </div>

                    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3 sm:gap-4">
                      {stage.folders.map((folder) => {
                        const cardPct =
                          folder.totalCount > 0
                            ? Math.round(
                                (folder.cardsLinked / folder.totalCount) * 100
                              )
                            : 0;

                        return (
                          <div
                            key={folder.className}
                            onClick={() => setOpenedFolderClass(folder.className)}
                            role="button"
                            tabIndex={0}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter')
                                setOpenedFolderClass(folder.className);
                            }}
                            className="group relative bg-white rounded-2xl border border-slate-200/85 p-3.5 sm:p-5 pt-5 sm:pt-6 hover:border-slate-300 hover:shadow-md active:scale-[0.99] transition-all cursor-pointer flex flex-col justify-between touch-manipulation"
                          >
                            <div
                              className={`absolute top-0 left-4 sm:left-5 h-1.5 w-10 sm:w-12 rounded-b-md ${theme.tabAccent}`}
                            />

                            <div>
                              <div className="flex items-start justify-between gap-2">
                                <div
                                  className={`h-9 w-9 sm:h-11 sm:w-11 rounded-xl sm:rounded-2xl ${theme.iconBg} ${theme.iconColor} flex items-center justify-center`}
                                >
                                  <Folder className="h-4 w-4 sm:h-5 sm:w-5 fill-current/15" />
                                </div>

                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    openCreateModal(folder.className);
                                  }}
                                  title={`Adicionar aluno em ${folder.className}`}
                                  className="p-2 -mr-1 -mt-1 rounded-xl text-slate-400 hover:text-slate-900 hover:bg-slate-100 active:bg-slate-200 transition-colors"
                                >
                                  <Plus className="h-4 w-4" />
                                </button>
                              </div>

                              <h3 className="mt-3 sm:mt-4 text-sm sm:text-base font-bold text-slate-900 group-hover:text-ces-green transition-colors leading-snug">
                                {folder.className}
                              </h3>

                              <div className="mt-1 flex items-center gap-1.5 text-xs text-slate-500">
                                <Users className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                                <span className="truncate">
                                  {folder.totalCount === 0
                                    ? 'Vazia'
                                    : `${folder.totalCount} aluno${
                                        folder.totalCount === 1 ? '' : 's'
                                      }`}
                                </span>
                              </div>
                            </div>

                            <div className="mt-3.5 sm:mt-4 pt-2.5 sm:pt-3 border-t border-slate-100">
                              <div className="flex items-center justify-between text-[10px] sm:text-[11px] text-slate-400 mb-1.5">
                                <span className="inline-flex items-center gap-1">
                                  <CreditCard className="h-3 w-3 shrink-0" />
                                  RFID
                                </span>
                                <span className="font-medium text-slate-600">
                                  {folder.cardsLinked}/{folder.totalCount}
                                </span>
                              </div>
                              <div className="h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
                                <div
                                  style={{ width: `${cardPct}%` }}
                                  className={`h-full rounded-full transition-all ${
                                    folder.totalCount > 0
                                      ? 'bg-ces-green'
                                      : 'bg-transparent'
                                  }`}
                                />
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </section>
                );
              })}
            </div>
          )}
        </>
      )}

      {/* Modal Criar / Editar Aluno & Cartão (Bottom Sheet no mobile) */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-lg w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-100 max-h-[92dvh] overflow-y-auto">
            <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                {editingStudent ? 'Editar aluno e cartão' : 'Novo aluno'}
              </h3>
              <button
                onClick={() => setShowModal(false)}
                className="p-2 -mr-1 rounded-xl text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSaveStudent} className="mt-4 sm:mt-5 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Nome completo
                </label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-sm focus:border-slate-400 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">
                    Matrícula
                  </label>
                  <input
                    type="text"
                    required
                    value={enrollmentCode}
                    onChange={(e) => setEnrollmentCode(e.target.value)}
                    className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-sm font-mono focus:border-slate-400 focus:outline-none"
                  />
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-xs font-semibold text-slate-600">
                      Pasta / Turma
                    </label>
                    <button
                      type="button"
                      onClick={() => setCustomClassMode((v) => !v)}
                      className="text-[11px] font-semibold text-ces-green hover:underline"
                    >
                      {customClassMode ? 'Lista padrão' : 'Subturma (A/B)'}
                    </button>
                  </div>

                  {customClassMode ? (
                    <input
                      type="text"
                      required
                      value={gradeClass}
                      onChange={(e) => setGradeClass(e.target.value)}
                      placeholder="Ex.: 1º Ano EM B"
                      className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-sm focus:border-slate-400 focus:outline-none"
                    />
                  ) : (
                    <select
                      value={gradeClass}
                      onChange={(e) => setGradeClass(e.target.value)}
                      className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3 py-2 text-base sm:text-sm bg-white focus:border-slate-400 focus:outline-none"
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
                <div className="flex items-center justify-between gap-2 mb-1">
                  <label className="block text-xs font-semibold text-slate-600">
                    Cartão RFID 125 kHz (opcional)
                  </label>
                  <button
                    type="button"
                    onClick={refreshLatestCard}
                    className="text-xs font-bold text-ces-green hover:underline"
                  >
                    Capturar último lido
                  </button>
                </div>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={cardUid}
                    onChange={(e) => setCardUid(e.target.value)}
                    placeholder="Ex.: 0005432198"
                    className="flex-1 min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-sm font-mono focus:border-slate-400 focus:outline-none"
                  />
                  {cardUid && (
                    <button
                      type="button"
                      onClick={() => setCardUid('')}
                      className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-500 hover:bg-slate-50"
                    >
                      Limpar
                    </button>
                  )}
                </div>
              </div>

              <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-3 sm:gap-6 pt-1">
                <label className="inline-flex items-center gap-2.5 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={isActive}
                    onChange={(e) => setIsActive(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-ces-green focus:ring-ces-green"
                  />
                  Matrícula ativa
                </label>

                <label className="inline-flex items-center gap-2.5 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={notifyGuardians}
                    onChange={(e) => setNotifyGuardians(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-ces-green focus:ring-ces-green"
                  />
                  Notificar responsável via Webhook
                </label>
              </div>

              {/* Responsável */}
              <div className="pt-3 border-t border-slate-100 space-y-2.5">
                <p className="text-xs font-semibold text-slate-500">
                  Responsável (opcional)
                </p>

                {editingStudent && editingStudent.guardians.length > 0 && (
                  <div className="space-y-1.5">
                    {editingStudent.guardians.map((g) => (
                      <div
                        key={g.id}
                        className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2.5 text-xs"
                      >
                        <span className="text-slate-700 truncate pr-2">
                          <strong>{g.full_name}</strong> • {g.phone}
                        </span>
                        <button
                          type="button"
                          onClick={() => handleRemoveGuardian(g.id)}
                          className="p-1 text-slate-400 hover:text-rose-600 shrink-0"
                        >
                          <Trash2 className="h-4 w-4" />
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
                    className="min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3 py-2 text-base sm:text-xs focus:border-slate-400 focus:outline-none"
                  />
                  <input
                    type="tel"
                    value={gPhone}
                    onChange={(e) => setGPhone(e.target.value)}
                    placeholder="(37) 99999-0000"
                    className="min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3 py-2 text-base sm:text-xs focus:border-slate-400 focus:outline-none"
                  />
                  {editingStudent ? (
                    <button
                      type="button"
                      onClick={handleAddGuardian}
                      className="min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                    >
                      + Adicionar contato
                    </button>
                  ) : (
                    <input
                      type="text"
                      value={gRel}
                      onChange={(e) => setGRel(e.target.value)}
                      placeholder="Parentesco"
                      className="min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3 py-2 text-base sm:text-xs focus:border-slate-400 focus:outline-none"
                    />
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2 pt-4 pb-2 sm:pb-0 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 sm:border-0 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="min-h-[44px] sm:min-h-0 rounded-xl bg-ces-green px-5 py-2 text-xs font-bold text-white hover:bg-ces-greenDark"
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
