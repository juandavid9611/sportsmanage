import { useRef, useState, useEffect, useCallback } from 'react';

import { revalidateTournaments, updateFinanceTournament } from 'src/actions/finance-tournaments';

import {
  adoptLineIds,
  statusPayload,
  draftToPayload,
  tournamentToDraft,
} from './finance-tournament-logic';

// ----------------------------------------------------------------------
// Presupuesto de UN torneo con guardado automático (montar con key={id}). La API reemplaza el torneo entero y exige
// la última `revision`: si otro admin guardó primero responde 409 y aquí queda en 'conflict' hasta recargar.

const SAVE_DELAY = 600;

export function useTournamentPlan(tournament) {
  const [draft, setDraft] = useState(() => tournamentToDraft(tournament));
  const [saveStatus, setSaveStatus] = useState('idle'); // idle | saving | saved | error | conflict
  const draftRef = useRef(draft);
  const dirty = useRef(false);
  const timer = useRef(null);
  const running = useRef(null);

  const updateDraft = useCallback((next) => {
    draftRef.current = next;
    setDraft(next);
  }, []);

  // Un guardado a la vez: el siguiente necesita la revisión que devuelve el anterior.
  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    while (running.current) {
      // eslint-disable-next-line no-await-in-loop
      await running.current.catch(() => {});
    }
    if (!dirty.current) return;
    const sent = draftRef.current;
    dirty.current = false;
    setSaveStatus('saving');
    running.current = updateFinanceTournament(tournament.id, draftToPayload(sent));
    try {
      const saved = await running.current;
      updateDraft({ ...adoptLineIds(draftRef.current, sent, saved), revision: saved.revision });
      setSaveStatus('saved');
    } catch (error) {
      dirty.current = true;
      setSaveStatus(error.status === 409 ? 'conflict' : 'error');
      throw error;
    } finally {
      running.current = null;
    }
  }, [tournament.id, updateDraft]);

  // El estado va en la misma fila y con la última revisión: así no choca con lo que se acaba de escribir.
  const changeStatus = useCallback(
    async (status) => {
      await flush();
      running.current = updateFinanceTournament(
        tournament.id,
        statusPayload(draftRef.current, status)
      );
      try {
        const saved = await running.current;
        updateDraft({ ...draftRef.current, revision: saved.revision });
      } finally {
        running.current = null;
      }
    },
    [flush, tournament.id, updateDraft]
  );

  // patch: objeto, o función (borrador) => objeto.
  const change = useCallback(
    (patch) => {
      const { current } = draftRef;
      updateDraft({ ...current, ...(typeof patch === 'function' ? patch(current) : patch) });
      dirty.current = true;
      clearTimeout(timer.current);
      timer.current = setTimeout(() => flush().catch(() => {}), SAVE_DELAY);
    },
    [flush, updateDraft]
  );

  // Descarta lo local y trae lo que guardó el otro admin (el efecto de abajo lo adopta).
  const reload = useCallback(async () => {
    clearTimeout(timer.current);
    dirty.current = false;
    await revalidateTournaments();
    setSaveStatus('idle');
  }, []);

  // Llegó una versión más nueva y no hay nada local pendiente: se adopta.
  useEffect(() => {
    if (dirty.current || running.current) return;
    if (tournament.revision > draftRef.current.revision) updateDraft(tournamentToDraft(tournament));
  }, [tournament, saveStatus, updateDraft]);

  useEffect(
    () => () => {
      flush().catch(() => {});
    },
    [flush]
  );

  return { draft, change, flush, reload, saveStatus, changeStatus };
}
