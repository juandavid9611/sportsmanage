// Cards of the area landing pages (`GET /insights/{pillar}`), pure (no React, no i18n instance) so it runs
// under `node --test`. The server decides the scope and the cards (D8): the pages render whatever comes
// back, in the server's order, and ignore card ids they do not know (A2 adds cards without a web release).
//
// Card shape from the API: { id, kind: 'stats' | 'ranking', stats?: {...}, rows?: [{...}] }.
// Formats: int (count), pct (0..100), money (plain number, the response `currency`), ratio (2 decimals),
// date (ISO day), flag (boolean: shows the field label when true).

const DEFAULT_CURRENCY = 'COP';

const f = (key, format = 'int') => ({ key, labelKey: `insight_field_${key}`, format });

const stats = (id, fields) => ({ titleKey: `insight_card_${id}`, kind: 'stats', fields });
const ranking = (id, rowFields, fields = []) => ({
  titleKey: `insight_card_${id}`,
  kind: 'ranking',
  fields,
  rowFields,
});

export const CARD_SPECS = {
  // Training (GET /insights/training)
  attendance: stats('attendance', [
    f('sessionsAttended'),
    f('sessionsTotal'),
    f('attendancePct', 'pct'),
    f('late'),
  ]),
  attendance_summary: stats('attendance_summary', [
    f('sessionsTotal'),
    f('membersTracked'),
    f('averageAttendancePct', 'pct'),
  ]),
  lowest_attendance: ranking('lowest_attendance', [f('attended'), f('total'), f('pct', 'pct')]),
  highest_attendance: ranking('highest_attendance', [f('attended'), f('total'), f('pct', 'pct')]),
  attendance_by_player: ranking('attendance_by_player', [f('attended'), f('total'), f('pct', 'pct')]),
  training_load: ranking('training_load', [
    f('sessions'),
    f('perWeek', 'ratio'),
    f('averageAttendancePct', 'pct'),
  ]),
  // Competitive (GET /insights/competitive)
  player: stats('player', [
    f('matchesPlayed'),
    f('matchesTotal'),
    f('goals'),
    f('assists'),
    f('mvp'),
    f('yellowCards'),
    f('redCards'),
    f('goalsPerMatch', 'ratio'),
  ]),
  player_callups: stats('player_callups', [
    f('minutes'),
    f('calledUp'),
    f('starts'),
    f('competitionsPlayed'),
  ]),
  team_record: stats('team_record', [
    f('played'),
    f('wins'),
    f('draws'),
    f('losses'),
    f('goalsFor'),
    f('goalsAgainst'),
  ]),
  top_scorers: ranking('top_scorers', [f('goals'), f('assists')]),
  top_assists: ranking('top_assists', [f('assists'), f('goals')]),
  discipline: ranking('discipline', [f('yellowCards'), f('redCards')]),
  mvp: ranking('mvp', [f('mvp')]),
  minutes_spread: ranking('minutes_spread', [f('minutes'), f('calledUp')], [f('totalMinutes')]),
  competition_records: ranking('competition_records', [
    f('played'),
    f('wins'),
    f('draws'),
    f('losses'),
    f('goalsFor'),
    f('goalsAgainst'),
  ]),
  // Financial (GET /insights/financial, plan 3.4 / 3.5)
  my_payments: stats('my_payments', [
    f('outstanding', 'money'),
    f('openCharges'),
    f('overdueCharges'),
    f('overdueAmount', 'money'),
    f('nextDueDate', 'date'),
    f('nextDueAmount', 'money'),
  ]),
  collection: stats('collection', [
    f('billed', 'money'),
    f('collected', 'money'),
    f('pending', 'money'),
    f('charges'),
    f('paidFull'),
    f('collectionPct', 'pct'),
  ]),
  receivables: stats('receivables', [
    f('outstanding', 'money'),
    f('overdueAmount', 'money'),
    f('overdueCharges'),
    f('openCharges'),
    f('debtors'),
  ]),
  top_debtors: ranking('top_debtors', [f('outstanding', 'money'), f('hasOverdue', 'flag')]),
  budget: stats('budget', [
    f('budgeted', 'money'),
    f('spentInBudget', 'money'),
    f('outOfBudget', 'money'),
    f('outOfBudgetCount'),
    f('spentAll', 'money'),
    f('remaining', 'money'),
    f('progressPct', 'pct'),
    f('over', 'flag'),
  ]),
  month_balance: stats('month_balance', [f('expected', 'money'), f('actual', 'money')]),
  cash: ranking('cash', [f('balance', 'money')], [f('total', 'money')]),
  // Field names not spelled out in plan 3.5 ("pending approval (count, amount), approved unpaid (count,
  // amount)"): these are the names agreed for A1; a different name renders "-" / "0" until aligned.
  expenses_pending: stats('expenses_pending', [
    f('pendingApprovalCount'),
    f('pendingApprovalAmount', 'money'),
    f('approvedUnpaidCount'),
    f('approvedUnpaidAmount', 'money'),
  ]),
};

// ----------------------------------------------------------------------

const isNumber = (value) => typeof value === 'number' && Number.isFinite(value);

export const DEFAULT_FORMATTERS = {
  int: (value) => new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 }).format(value),
  pct: (value) => `${Math.round(value)}%`,
  ratio: (value) => new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value),
  money: (value, currency) =>
    new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    }).format(value),
  date: (value) => String(value).slice(0, 10),
};

function formatValue(raw, field, { fmt, currency, t }) {
  if (field.format === 'flag') return raw ? t(field.labelKey) : '';
  if (field.format === 'date') return raw ? fmt.date(raw) : '-';
  const value = typeof raw === 'string' && raw.trim() !== '' ? Number(raw) : raw;
  if (!isNumber(value)) return field.format === 'int' ? '0' : '-';
  if (field.format === 'money') return fmt.money(value, currency);
  return fmt[field.format](value);
}

const mapValue = (source, field, ctx) => {
  const raw = source?.[field.key];
  return { key: field.key, format: field.format, raw, value: formatValue(raw, field, ctx) };
};

// response = the API envelope; t = i18n `t`; formatters = overrides of DEFAULT_FORMATTERS (the pages
// pass the app's locale-aware fNumber / fCurrency / fDate). Returns the cards ready to render:
// { id, title, kind, stats: [{ key, label, format, raw, value }], columns: [{ key, label, format }],
//   rows: [{ id, name, values: [{ key, format, raw, value }] }] }.
export function cardsToView(response, t, formatters = {}) {
  const cards = Array.isArray(response?.cards) ? response.cards : [];
  const ctx = {
    t,
    fmt: { ...DEFAULT_FORMATTERS, ...formatters },
    currency: response?.currency || DEFAULT_CURRENCY,
  };

  return cards
    .filter((card) => card && CARD_SPECS[card.id])
    .map((card) => {
      const spec = CARD_SPECS[card.id];
      const source = card.stats && typeof card.stats === 'object' ? card.stats : card;
      const rowFields = spec.rowFields || [];
      return {
        id: card.id,
        title: t(spec.titleKey),
        kind: spec.kind,
        stats: (spec.fields || []).map((field) => ({
          ...mapValue(source, field, ctx),
          label: t(field.labelKey),
        })),
        columns: rowFields.map((field) => ({
          key: field.key,
          label: t(field.labelKey),
          format: field.format,
        })),
        rows: (Array.isArray(card.rows) ? card.rows : []).map((row, index) => ({
          id: row?.userId || row?.id || row?.competitionId || row?.workspaceId || String(index),
          name: row?.name || '-',
          values: rowFields.map((field) => mapValue(row, field, ctx)),
        })),
      };
    });
}

// ----------------------------------------------------------------------

// D8: the layout follows the server's scope, never the client role. Anything but a team scope is `self`.
export function scopeLayout(scope) {
  return scope?.kind === 'workspace' || scope?.kind === 'account' ? 'team' : 'self';
}

// Financial pillar (A1): `scope.kind` is 'self' | 'account' and `scope.clubWideOmitted` lives INSIDE
// `scope` (true when an admin narrowed to a category: budget, month_balance and cash are left out).
export function financeScope(response) {
  const scope = response?.scope;
  return {
    kind: scope?.kind === 'account' ? 'account' : 'self',
    showCategory: scope?.kind === 'account',
    clubWideOmitted: scope?.kind === 'account' && scope?.clubWideOmitted === true,
  };
}

export const ERROR_LOCALE_KEYS = {
  forbidden: 'insight_error_forbidden',
  unavailable: 'insight_error_unavailable',
  generic: 'insight_error_generic',
};

// 403: no access; 404 (pillar not deployed yet, e.g. financial before A1) and 503 (service not
// configured): not available; anything else: could not load.
export function errorKind(status) {
  if (status === 403) return 'forbidden';
  if (status === 404 || status === 503) return 'unavailable';
  return 'generic';
}

const byName = (a, b) => (a.name || '').localeCompare(b.name || '', 'es', { sensitivity: 'base' });

// Category filter options. Account scope (admin): every workspace of the account; workspace scope
// (coach): the workspaces the caller coaches (the server rejects any other); self: no filter.
export function categoryOptions(scope, { workspaces, allWorkspaces } = {}) {
  if (scope?.kind === 'account') {
    const source = allWorkspaces?.length ? allWorkspaces : workspaces || [];
    return source.filter((workspace) => workspace?.id).sort(byName);
  }
  if (scope?.kind === 'workspace') {
    return (workspaces || [])
      .filter((workspace) => workspace?.id && workspace.role === 'coach')
      .sort(byName);
  }
  return [];
}

// Default `period` of the financial pillar: the current month in America/Bogota, `YYYY-MM`.
export function currentPeriod(now = new Date()) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Bogota',
    year: 'numeric',
    month: '2-digit',
  }).formatToParts(now);
  const year = parts.find((part) => part.type === 'year')?.value;
  const month = parts.find((part) => part.type === 'month')?.value;
  return `${year}-${month}`;
}

// Every translation key of the cards (locale-keys.test.js checks them in es and en).
export const INSIGHT_LOCALE_KEYS = [
  ...new Set([
    ...Object.values(CARD_SPECS).flatMap((spec) => [
      spec.titleKey,
      ...(spec.fields || []).map((field) => field.labelKey),
      ...(spec.rowFields || []).map((field) => field.labelKey),
    ]),
    ...Object.values(ERROR_LOCALE_KEYS),
  ]),
];
