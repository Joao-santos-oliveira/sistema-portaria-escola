export type StageId = 'ALL' | 'INFANTIL' | 'FUND_I' | 'FUND_II' | 'MEDIO';

export interface SchoolStageGroup {
  id: Exclude<StageId, 'ALL'>;
  label: string;
  shortLabel: string;
  classes: string[];
}

export const SCHOOL_STAGES: SchoolStageGroup[] = [
  {
    id: 'INFANTIL',
    label: 'Educação Infantil',
    shortLabel: 'Ed. Infantil',
    classes: ['Maternal I', 'Maternal II', '1º Período', '2º Período'],
  },
  {
    id: 'FUND_I',
    label: 'Ensino Fundamental I (1º ao 5º Ano)',
    shortLabel: 'Fundamental I',
    classes: ['1º Ano EF', '2º Ano EF', '3º Ano EF', '4º Ano EF', '5º Ano EF'],
  },
  {
    id: 'FUND_II',
    label: 'Ensino Fundamental II (6º ao 9º Ano)',
    shortLabel: 'Fundamental II',
    classes: ['6º Ano EF', '7º Ano EF', '8º Ano EF', '9º Ano EF'],
  },
  {
    id: 'MEDIO',
    label: 'Ensino Médio (1º ao 3º EM)',
    shortLabel: 'Ensino Médio',
    classes: ['1º Ano EM', '2º Ano EM', '3º Ano EM'],
  },
];

export const ALL_STANDARD_CLASSES: string[] = SCHOOL_STAGES.flatMap(
  (s) => s.classes
);

export function inferStageForClass(gradeClass: string): Exclude<StageId, 'ALL'> {
  const clean = (gradeClass || '').trim();
  const exact = SCHOOL_STAGES.find((s) =>
    s.classes.some((c) => c.toLowerCase() === clean.toLowerCase())
  );
  if (exact) return exact.id;

  const low = clean.toLowerCase();
  if (
    low.includes('maternal') ||
    low.includes('período') ||
    low.includes('periodo') ||
    low.includes('infantil') ||
    low.includes('berç')
  ) {
    return 'INFANTIL';
  }
  if (
    low.split(/\s+/).includes('em') ||
    low.includes('médio') ||
    low.includes('medio')
  ) {
    return 'MEDIO';
  }
  if (/[1-5][ºoª]?\s*ano/.test(low)) {
    return 'FUND_I';
  }
  if (/[6-9][ºoª]?\s*ano/.test(low)) {
    return 'FUND_II';
  }
  return 'FUND_II';
}

export function getPedagogicalOrder(gradeClass: string): number {
  const clean = (gradeClass || '').trim().toLowerCase();
  const stdIdx = ALL_STANDARD_CLASSES.findIndex(
    (c) => c.toLowerCase() === clean
  );
  if (stdIdx !== -1) return stdIdx * 10;

  if (clean.includes('maternal i') && !clean.includes('ii')) return 1;
  if (clean.includes('maternal ii')) return 11;
  if (clean.includes('1º período') || clean.includes('1o periodo')) return 21;
  if (clean.includes('2º período') || clean.includes('2o periodo')) return 31;

  if (clean.split(/\s+/).includes('em') || clean.includes('médio')) {
    for (const yr of [1, 2, 3]) {
      if (clean.includes(`${yr}`)) return (12 + yr) * 10 + 5;
    }
    return 165;
  }

  for (let yr = 1; yr <= 9; yr++) {
    if (clean.includes(`${yr}º ano`) || clean.includes(`${yr}o ano`)) {
      return (3 + yr) * 10 + 5;
    }
  }
  return 999;
}
