import { useRef, useState, useEffect, useCallback } from 'react';

import { updateWeek } from 'src/actions/microcycles';

// ----------------------------------------------------------------------

const DELAY = 900;

const formOf = (week) => ({
  startDate: week.startDate,
  endDate: week.endDate,
  type: week.type,
  objective: week.objective,
  matchPlan: week.matchPlan,
  principles: week.principles,
  setPieces: week.setPieces,
  days: week.days.map(({ date, orientation, load, note }) => ({ date, orientation, load, note })),
});

// Saves the texts and the days of a week a moment after the last change, one request at a time.
// state: 'saved' | 'dirty' | 'saving' | 'error' (retries on the next change or with `retry`) | 'conflict'
// `flush` saves what is pending and answers the saved version, or false.
// On a conflict nothing else is sent and what was typed stays on the screen until `reset`.
export function useWeekAutosave(week, workspaceId) {
  const [form, setForm] = useState(() => formOf(week));
  const [state, setState] = useState('saved');
  const formRef = useRef(form);
  const updatedAtRef = useRef(week.updatedAt);
  const timerRef = useRef(null);
  const savingRef = useRef(null);
  const pendingRef = useRef(false);
  const conflictRef = useRef(false);

  const flush = useCallback(async () => {
    clearTimeout(timerRef.current);
    if (savingRef.current) await savingRef.current;
    if (!pendingRef.current) return updatedAtRef.current;
    if (conflictRef.current) return false;

    pendingRef.current = false;
    setState('saving');
    savingRef.current = updateWeek(week.id, { ...formRef.current, updatedAt: updatedAtRef.current }, workspaceId)
      .then((saved) => {
        updatedAtRef.current = saved.updatedAt;
        setState(pendingRef.current ? 'dirty' : 'saved');
        return saved.updatedAt;
      })
      .catch((error) => {
        console.error(error);
        pendingRef.current = true;
        conflictRef.current = error?.status === 409;
        setState(conflictRef.current ? 'conflict' : 'error');
        return false;
      });
    const ok = await savingRef.current;
    savingRef.current = null;
    return ok;
  }, [week.id, workspaceId]);

  const change = useCallback(
    (changes) => {
      formRef.current = { ...formRef.current, ...changes };
      pendingRef.current = true;
      setForm(formRef.current);
      if (conflictRef.current) return;
      setState('dirty');
      clearTimeout(timerRef.current);
      timerRef.current = setTimeout(flush, DELAY);
    },
    [flush]
  );

  const changeDay = useCallback(
    (date, changes) =>
      change({ days: formRef.current.days.map((day) => (day.date === date ? { ...day, ...changes } : day)) }),
    [change]
  );

  const reset = useCallback((fresh) => {
    clearTimeout(timerRef.current);
    pendingRef.current = false;
    conflictRef.current = false;
    updatedAtRef.current = fresh.updatedAt;
    formRef.current = formOf(fresh);
    setForm(formRef.current);
    setState('saved');
  }, []);

  // The week moved on by another way (submitted, reviewed, a new version, another device).
  useEffect(() => {
    if (state === 'saved' && !pendingRef.current && week.updatedAt !== updatedAtRef.current) reset(week);
  }, [reset, state, week]);

  // Leaving the page saves what was still waiting; closing the browser asks first.
  useEffect(
    () => () => {
      flush();
    },
    [flush]
  );
  useEffect(() => {
    if (state === 'saved') return undefined;
    const warn = (event) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [state]);

  return { form, state, change, changeDay, flush, reset };
}
