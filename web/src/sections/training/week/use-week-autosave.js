import { useCallback } from 'react';

import { updateWeek } from 'src/actions/microcycles';

import { useAutosave } from '../plan/use-autosave';

// ----------------------------------------------------------------------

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

export function useWeekAutosave(week, workspaceId) {
  const autosave = useAutosave({
    source: week,
    formOf,
    save: (form, updatedAt) => updateWeek(week.id, { ...form, updatedAt }, workspaceId),
  });
  const { change, form } = autosave;

  const changeDay = useCallback(
    (date, changes) =>
      change({ days: form.days.map((day) => (day.date === date ? { ...day, ...changes } : day)) }),
    [change, form.days]
  );

  return { ...autosave, changeDay };
}
