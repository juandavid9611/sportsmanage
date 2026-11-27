// "Torneos del Club" / Compromiso rules. Pure and import-free: the node tests reach this file directly
// (src/actions/engagement.js re-exports both functions for the screens).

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
