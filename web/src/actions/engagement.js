import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axios, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// "Torneos del Club" / Compromiso: the club's own team competing in
// external tournaments (NOT the bracket organizer in actions/tournament.js).
// Server-backed (/club-tournaments, club accounts only), workspace-scoped.
//
// The API speaks camelCase; the views were written against snake_case rows,
// so the mapping lives here, in one place, and the views stay untouched:
//   tournament  { id, workspaceId, name, category, created_at }
//   roster row  { id, tournament_id, user_id, guest_name, number, position }
// The matches of a competition are club events (`/events?competition_id=`):
// see useGetCompetitionMatches and the lineup writes in src/actions/club-events.js.
//
// Player identity still comes from the real Usuarios (src/actions/user.js):
// pass `users` (from useGetUsers) into useGetEngagementRoster to join names.

const CLUB_ENDPOINT = endpoints.clubTournaments;

function url(path, workspaceId) {
  return `${CLUB_ENDPOINT}${path}?workspace_id=${workspaceId}`;
}

// Club writes can change events too (a tournament delete takes its matches out of it, a roster removal strips
// the entry from their lineups), so the cached /events keys are refreshed with the club ones.
function revalidateClub() {
  return mutate(
    (key) =>
      typeof key === 'string' &&
      (key.startsWith(CLUB_ENDPOINT) || key.startsWith(`${endpoints.events}?`) || key.startsWith(`${endpoints.events}/`))
  );
}

// ── Mapping ───────────────────────────────────────────────────────────

function fromApiTournament(t) {
  return { ...t, created_at: t.createdAt };
}

function fromApiRoster(r) {
  return {
    id: r.id,
    tournament_id: r.tournamentId,
    user_id: r.userId || null,
    guest_name: r.guestName || null,
    number: r.number,
    position: r.position,
  };
}

// ── Torneos ───────────────────────────────────────────────────────────

export function useGetEngagementTournaments(workspaceId) {
  const { data, isLoading, error } = useSWR(
    workspaceId ? url('', workspaceId) : null,
    async (key) => (await fetcher(key)).map(fromApiTournament)
  );
  return useMemo(
    () => ({ tournaments: data || [], tournamentsLoading: isLoading, tournamentsError: error }),
    [data, isLoading, error]
  );
}

export async function createEngagementTournament({ name, category }, workspaceId) {
  const res = await axios.post(url('', workspaceId), { name, category: category || '' });
  await revalidateClub();
  return fromApiTournament(res.data);
}

// Cascades the roster server-side; its matches leave the competition.
export async function deleteEngagementTournament(id, workspaceId) {
  await axios.delete(url(`/${id}`, workspaceId));
  await revalidateClub();
}

// ── Plantilla (roster ↔ Usuarios reales) ─────────────────────────────

function joinRosterEntry(entry, users) {
  const user = entry.user_id ? users.find((u) => u.id === entry.user_id) : null;
  return {
    id: entry.id,
    tournament_id: entry.tournament_id,
    user_id: entry.user_id || null,
    isGuest: !entry.user_id,
    name: user?.name || entry.guest_name || '(sin nombre)',
    avatarUrl: user?.avatarUrl || null,
    number: entry.number,
    position: entry.position,
  };
}

export function useGetEngagementRoster(tournamentId, users, workspaceId) {
  const { data, isLoading, error } = useSWR(
    tournamentId && workspaceId ? url(`/${tournamentId}/roster`, workspaceId) : null,
    async (key) => (await fetcher(key)).map(fromApiRoster)
  );
  const roster = useMemo(
    () => (data || []).map((e) => joinRosterEntry(e, users || [])),
    [data, users]
  );
  return { roster, rosterLoading: isLoading, rosterError: error };
}

// Every tournament the signed-in user is rostered in, across this workspace
// (the API resolves "me" from the token).
export function useGetEngagementTournamentsForUser(userId, workspaceId) {
  const { data, isLoading } = useSWR(
    userId && workspaceId ? `${url('/mine', workspaceId)}&user=${userId}` : null,
    async (key) => {
      const rows = await fetcher(key.replace(/&user=.*$/, ''));
      return rows.map((row) => ({
        rosterEntryId: row.rosterEntryId,
        tournament: fromApiTournament(row.tournament),
      }));
    }
  );
  return { entries: data || [], entriesLoading: isLoading };
}

// entry: { user_id?, guest_name?, number?, position? } — one of user_id / guest_name.
export async function addToEngagementRoster(tournamentId, entry, workspaceId) {
  const res = await axios.post(url(`/${tournamentId}/roster`, workspaceId), {
    userId: entry.user_id || null,
    guestName: entry.guest_name || null,
    number: entry.number ?? null,
    position: entry.position || '',
  });
  await revalidateClub();
  return fromApiRoster(res.data);
}

// entries: same shape as addToEngagementRoster's `entry`. Returns
// { results: [{ index, ok, error? }], added, failed } so the caller can tell
// the user exactly which rows failed.
export async function bulkAddToEngagementRoster(tournamentId, entries, workspaceId) {
  const res = await axios.post(url(`/${tournamentId}/roster/bulk`, workspaceId), {
    entries: entries.map((entry) => ({
      userId: entry.user_id || null,
      guestName: entry.guest_name || null,
      number: entry.number ?? null,
      position: entry.position || '',
    })),
  });
  await revalidateClub();
  return res.data;
}

// patch: { number?, position?, guest_name? } (the API only accepts these).
export async function updateEngagementRosterEntry(tournamentId, entryId, patch, workspaceId) {
  const body = {};
  if ('number' in patch) body.number = patch.number;
  if ('position' in patch) body.position = patch.position || '';
  if ('guest_name' in patch) body.guestName = patch.guest_name;
  const res = await axios.put(url(`/${tournamentId}/roster/${entryId}`, workspaceId), body);
  await revalidateClub();
  return fromApiRoster(res.data);
}

export async function removeFromEngagementRoster(tournamentId, entryId, workspaceId) {
  await axios.delete(url(`/${tournamentId}/roster/${entryId}`, workspaceId));
  await revalidateClub();
}

// matches (from useGetCompetitionMatches) -> { [matchId]: lineup } for the
// registered ones: a coach saved the call-up (`lineup_saved_at`, the
// lineup's `saved_at`). A call-up that only followed attendance (the server
// rule) does not register a match.
export function getLineupsByMatch(matches) {
  const map = {};
  (matches || []).forEach((m) => {
    if (m.lineup?.saved_at) map[m.id] = m.lineup;
  });
  return map;
}

// ── Compromiso (derivado, nunca se guarda aparte) ────────────────────
// partidos registrados = partidos del torneo con convocatoria guardada
// (mismo denominador para todos los jugadores de la plantilla).
export function computeCompromisoStats(roster, lineupsByMatch) {
  const registeredMatchIds = Object.keys(lineupsByMatch);
  const partidosRegistrados = registeredMatchIds.length;

  return roster.map((player) => {
    let vecesConvocado = 0;
    let titulares = 0;
    let suplentes = 0;
    let minutos = 0;

    registeredMatchIds.forEach((matchId) => {
      const entry = lineupsByMatch[matchId]?.entries?.find((e) => e.roster_entry_id === player.id);
      if (!entry?.called_up) return;
      vecesConvocado += 1;
      if (entry.lineup_status === 'starter') titulares += 1;
      if (entry.lineup_status === 'sub') suplentes += 1;
      minutos += Number(entry.minutes) || 0;
    });

    const pj = titulares + suplentes;
    const compromiso = partidosRegistrados > 0 ? vecesConvocado / partidosRegistrados : 0;

    return {
      player,
      vecesConvocado,
      partidosRegistrados,
      compromiso,
      pj,
      titulares,
      suplentes,
      minutos,
    };
  });
}
