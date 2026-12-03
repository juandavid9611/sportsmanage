// Sporting career ("Trayectoria") view helpers: pure functions over the `GET /career/{id}` answer, so the screen, the
// PDF and the CSV read the same numbers. Tested with `node --test` (career-view.test.js).
//
// The answer (camelCase): { userId, roles, generatedAt,
//   player: { totals, competitions: [{ competitionId, name, category, workspaceId, workspaceName, number, position,
//             totals, matches: [{ eventId, startAt, category, opponent, competitionId, goalsFor, goalsAgainst,
//             result, calledUp, attended, played, lineupStatus, minutes, goals, assists, mvp, yellowCard, redCard,
//             late }] }], workspaces },
//   coach:  { totals, competitions: [{ ...same head, totals, matches: [{ ...match head, result }] }], workspaces } }

const EMPTY = { totals: {}, competitions: [], workspaces: [] };

export function careerSections(career) {
  return { player: career?.player || EMPTY, coach: career?.coach || EMPTY };
}

// The DT tab shows for anyone with a coach role or at least one match in a match's coaching staff.
export function hasCoachCareer(career) {
  return (career?.roles || []).includes('coach') || (career?.coach?.totals?.matches || 0) > 0;
}

export function hasPlayerCareer(career) {
  const t = career?.player?.totals || {};
  return (t.calledUp || 0) + (t.matchesPlayed || 0) + (t.competitions || 0) > 0;
}

// "YYYY-MM-DD" of an ISO instant in club time (America/Bogota).
export function careerDate(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Bogota',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(date);
}

export function scoreLabel(match) {
  if (match?.goalsFor == null || match?.goalsAgainst == null) return '';
  return `${match.goalsFor} - ${match.goalsAgainst}`;
}

// W-D-L as "3G 1E 2P" style parts, for chips and the PDF.
export function recordParts(totals) {
  return { wins: totals?.wins || 0, draws: totals?.draws || 0, losses: totals?.losses || 0 };
}

export function seasonsLabel(totals) {
  const seasons = totals?.seasons || [];
  if (!seasons.length) return '';
  const first = seasons[0];
  const last = seasons[seasons.length - 1];
  return first === last ? String(first) : `${first} - ${last}`;
}

// Default "Cuerpo técnico" of a new match: the person creating it, when they are an active coach of that workspace
// (the coach's career counts the matches where they are staff, so nobody is credited with matches they did not
// direct). Users come from useGetUsers; each carries `memberships: [{ workspace_id, role, status }]`.
export function defaultStaff(users, workspaceId, currentUserId) {
  if (!workspaceId || !currentUserId) return [];
  const me = (users || []).find((u) => u.id === currentUserId);
  const coaches = (me?.memberships || []).some(
    (m) =>
      m.workspace_id === workspaceId && m.role === 'coach' && (m.status || 'active') === 'active'
  );
  return coaches ? [currentUserId] : [];
}

// ── CSV ──

// A text cell that starts with = + - @ (or a tab / CR) would run as a formula in Excel: it gets a leading quote.
// Numbers (minutes, goals) are left alone.
function csvCell(value) {
  if (value == null) return '';
  let text = String(value);
  if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\n\r;]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function toCsv(rows) {
  return rows.map((r) => r.map(csvCell).join(',')).join('\n');
}

// `labels` carries the translated words so this file stays free of i18n: { noCompetition, starter, sub, calledUp,
// notCalledUp, yes, results: { win, draw, loss }, headers: { player: [...], coach: [...] } }.
export function careerCsv(career, labels) {
  const { player, coach } = careerSections(career);
  const compName = (g) => g.name || labels.noCompetition;
  const status = (m) => {
    if (m.lineupStatus === 'starter') return labels.starter;
    if (m.lineupStatus === 'sub') return labels.sub;
    return m.calledUp ? labels.calledUp : labels.notCalledUp;
  };
  const flag = (v) => (v ? labels.yes : '');
  const result = (m) => (m.result ? labels.results[m.result] : '');

  const rows = [labels.headers.player];
  player.competitions.forEach((g) =>
    g.matches.forEach((m) =>
      rows.push([
        compName(g),
        g.category || '',
        g.workspaceName || '',
        careerDate(m.startAt),
        m.opponent,
        scoreLabel(m),
        result(m),
        status(m),
        m.minutes,
        m.goals,
        m.assists,
        flag(m.mvp),
        flag(m.yellowCard),
        flag(m.redCard),
      ])
    )
  );
  if (coach.competitions.length) {
    rows.push([]);
    rows.push(labels.headers.coach);
    coach.competitions.forEach((g) =>
      g.matches.forEach((m) =>
        rows.push([
          compName(g),
          g.category || '',
          g.workspaceName || '',
          careerDate(m.startAt),
          m.opponent,
          scoreLabel(m),
          result(m),
        ])
      )
    );
  }
  return toCsv(rows);
}

export function careerFileName(name, ext) {
  const base = (name || '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^A-Za-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
  return base ? `trayectoria_${base}.${ext}` : `trayectoria.${ext}`;
}
