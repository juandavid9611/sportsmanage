import { useRef, useState, useEffect, useCallback } from 'react';

// ----------------------------------------------------------------------

const DELAY = 900;

// Saves a plan (a week, a season, a mesocycle) a moment after the last change, one request at a time.
// `source`: what the server has, with its `updatedAt`. `formOf(source)`: what is edited of it.
// `save(form, updatedAt)` answers the saved version.
// state: 'saved' | 'dirty' | 'saving' | 'error' (retries on the next change or with `retry`) | 'conflict'
// `flush` saves what is pending and answers the saved version, or false.
// On a conflict nothing else is sent and what was typed stays on the screen until `reset`.
export function useAutosave({ source, formOf, save }) {
  const [form, setForm] = useState(() => formOf(source));
  const [state, setState] = useState('saved');
  const formRef = useRef(form);
  const updatedAtRef = useRef(source.updatedAt);
  const timerRef = useRef(null);
  const savingRef = useRef(null);
  const pendingRef = useRef(false);
  const conflictRef = useRef(false);
  const callsRef = useRef({ formOf, save });
  callsRef.current = { formOf, save };

  const flush = useCallback(async () => {
    clearTimeout(timerRef.current);
    if (savingRef.current) await savingRef.current;
    if (!pendingRef.current) return updatedAtRef.current;
    if (conflictRef.current) return false;

    pendingRef.current = false;
    setState('saving');
    savingRef.current = callsRef.current
      .save(formRef.current, updatedAtRef.current)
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
  }, []);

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

  const reset = useCallback((fresh) => {
    clearTimeout(timerRef.current);
    pendingRef.current = false;
    conflictRef.current = false;
    updatedAtRef.current = fresh.updatedAt;
    formRef.current = callsRef.current.formOf(fresh);
    setForm(formRef.current);
    setState('saved');
  }, []);

  // The plan moved on by another way (submitted, reviewed, a new version, another device).
  useEffect(() => {
    if (state === 'saved' && !pendingRef.current && source.updatedAt !== updatedAtRef.current)
      reset(source);
  }, [reset, source, state]);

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

  return { form, state, change, flush, reset };
}
