import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';
import { useRef, useMemo, useState, useEffect, useCallback } from 'react';

import { saveBudgetQuantities } from 'src/actions/budgets';

import { toast } from 'src/components/snackbar';

import { rowsToPlan, planToRows } from './budget-logic';

// ----------------------------------------------------------------------
// Plan de UN mes con guardado automático (montar con key={month}). Lo que se edita vive en `draft` hasta que la API
// lo confirma; solo se mandan las líneas tocadas, así no se pisa lo que otro admin guardó entretanto.

const SAVE_DELAY = 600;

export function useBudgetPlan({ month, rows, items }) {
  const { t } = useTranslation();
  const translate = useRef(t);
  translate.current = t;
  const saved = useMemo(() => rowsToPlan(rows, items), [rows, items]);
  const [draft, setDraft] = useState({});
  const [saveStatus, setSaveStatus] = useState('idle'); // idle | saving | saved | error
  const draftRef = useRef({});
  const timer = useRef(null);
  const running = useRef(null);

  const updateDraft = useCallback((next) => {
    draftRef.current = next;
    setDraft(next);
  }, []);

  // Un guardado a la vez: si hay uno en curso se espera, para que el último valor gane.
  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    while (running.current) {
      // eslint-disable-next-line no-await-in-loop
      await running.current.catch(() => {});
    }
    const sent = draftRef.current;
    if (!Object.keys(sent).length) return;
    setSaveStatus('saving');
    running.current = saveBudgetQuantities(month, planToRows(sent));
    try {
      await running.current;
      updateDraft(
        Object.fromEntries(
          Object.entries(draftRef.current).filter(([id, line]) => line !== sent[id])
        )
      );
      setSaveStatus('saved');
    } catch (error) {
      setSaveStatus('error');
      throw error;
    } finally {
      running.current = null;
    }
  }, [month, updateDraft]);

  // { [itemId]: { quantity, unit_cost } }; quantity 0 = quitar del mes.
  const setLines = useCallback(
    (lines) => {
      updateDraft({ ...draftRef.current, ...lines });
      clearTimeout(timer.current);
      timer.current = setTimeout(() => flush().catch(() => {}), SAVE_DELAY);
    },
    [flush, updateDraft]
  );

  // Al salir del mes o de la página se guarda lo que falte. Aquí ya no hay pantalla donde reintentar: se avisa.
  useEffect(
    () => () => {
      flush().catch(() =>
        toast.error(
          translate.current('label_budget_save_lost', {
            month: dayjs(`${month}-01`).format('MMMM'),
          })
        )
      );
    },
    [flush, month]
  );

  const plan = useMemo(
    () =>
      Object.fromEntries(
        Object.entries({ ...saved, ...draft }).filter(([, line]) => line.quantity > 0)
      ),
    [saved, draft]
  );

  return { plan, setLines, flush, saveStatus };
}
