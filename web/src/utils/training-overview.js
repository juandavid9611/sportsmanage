/* eslint-disable import/extensions */
// Las cuentas del resumen de quien revisa. Cada fila es un entrenador en una categoría, como la entrega la API.
// Sin dependencias, para probarlo con `node --test`.
import { addDays, sessionMinutes } from './training-week.js';
import { isDue, realLoad, plannedLoad } from './training-load.js';

export const CONTENTS = ['tactical', 'technical', 'physical', 'psychological', 'set_pieces'];
const SUBMITTED = ['sent', 'approved', 'rejected'];

const sum = (values) => values.reduce((total, value) => total + value, 0);
// Con menos de la mitad del tiempo marcado, cualquier conclusión sería injusta con el entrenador.
const isEnough = (part, total) => part > 0 && part * 2 >= total;
const inside = (part, day) => part.startDate <= day && day <= part.endDate;
// Lo que se sabe que no se entrenó no cuenta como trabajado.
const workedIn = (row) => row.sessions.filter((session) => session.result?.outcome !== 'not_done');

// De las semanas que ya tocaba entregar, o que se entregaron antes: cuántas a tiempo, tarde y sin entregar.
export function complianceOf(rows) {
  const weeks = rows.flatMap((row) => row.weeks);
  const submitted = weeks.filter((week) => SUBMITTED.includes(week.state));
  const late = submitted.filter((week) => week.late).length;
  const missing = weeks.filter((week) => week.state === 'missing').length;
  return {
    late,
    missing,
    onTime: submitted.length - late,
    total: submitted.length + missing,
    pending: weeks.filter((week) => week.state === 'sent').length,
  };
}

// Entrenos de días que ya llegaron, y en cuántos se contó cómo salió.
export function recordedOf(rows, today) {
  const due = rows.flatMap((row) => row.sessions).filter((session) => isDue(session, today));
  return { total: due.length, count: due.filter((session) => session.result).length };
}

// En qué se usó el tiempo, frente al reparto que pedía el mesociclo de cada día. Los porcentajes salen solo de los
// ejercicios que dicen qué trabajan (`tagged` de `minutes`). `target` es null si el mesociclo no tiene reparto.
export function contentsOf(row) {
  const worked = Object.fromEntries(CONTENTS.map((name) => [name, 0]));
  const wanted = { ...worked };
  let minutes = 0;
  workedIn(row).forEach((session) => {
    session.exercises.forEach((exercise) => {
      if (exercise.content) worked[exercise.content] += Number(exercise.durationMinutes) || 0;
    });
    const length = sessionMinutes(session);
    minutes += length;
    const mesocycle = row.seasons.flatMap((season) => season.mesocycles).find((item) => inside(item, session.day));
    if (mesocycle) {
      CONTENTS.forEach((name) => {
        wanted[name] += length * (mesocycle.content[name] || 0);
      });
    }
  });
  const tagged = sum(Object.values(worked));
  const target = sum(Object.values(wanted));
  const percent = (part, total) => (total ? Math.round((part / total) * 100) : null);
  return {
    minutes,
    tagged,
    enough: isEnough(tagged, minutes),
    items: CONTENTS.map((name) => ({
      name,
      share: percent(worked[name], tagged),
      target: percent(wanted[name], target),
    })),
  };
}

// Los momentos del juego de los que habla la temporada y en los que nadie ha trabajado. null: no se puede saber, porque pocos
// ejercicios dicen su momento o la temporada no tiene principios.
export function untouchedMoments(row) {
  const asked = [...new Set(row.seasons.flatMap((season) => season.moments))];
  const exercises = workedIn(row).flatMap((session) => session.exercises);
  const marked = exercises.filter((exercise) => exercise.moment);
  const enough = isEnough(sessionMinutes({ exercises: marked }), sessionMinutes({ exercises }));
  const worked = new Set(marked.map((exercise) => exercise.moment));
  return asked.length && enough ? asked.filter((moment) => !worked.has(moment)) : null;
}

// La carga de cada semana. null en las categorías más pequeñas, que trabajan sin cargas.
export function loadsOf(row, mondays) {
  if (row.seasons.some((season) => season.stage === 'initiation')) return null;
  const total = (sessions, loadOf) => {
    const loads = sessions.map(loadOf).filter((load) => load !== null);
    return loads.length ? sum(loads) : null;
  };
  return mondays.map((monday) => {
    const sessions = row.sessions.filter((item) => item.day >= monday && item.day <= addDays(monday, 6));
    return { monday, planned: total(sessions, plannedLoad), real: total(sessions, realLoad) };
  });
}
