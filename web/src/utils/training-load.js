/* eslint-disable import/extensions */
// Carga de entrenamiento: minutos × esfuerzo del grupo (0 a 10). Sin dependencias, para probarlo con `node --test`.
// Una carga `null` es "no se sabe"; un 0 es un descanso o una sesión que no se entrenó.
import { localDay, sessionMinutes } from './training-week.js';

// Lo que elige el entrenador, de muy suave a muy duro: cada opción guarda el centro de su tramo de la escala 0 a 10.
export const EFFORTS = [1, 3, 5, 7, 9];
export const effortLevel = (rpe) => Math.min(EFFORTS.length - 1, Math.floor(rpe / 2));

const known = (value) => value !== null && value !== undefined;

export const plannedLoad = (session) => {
  const minutes = sessionMinutes(session);
  return known(session.expectedRpe) && minutes ? minutes * session.expectedRpe : null;
};

export const realLoad = ({ result }) => {
  if (!result) return null;
  if (result.outcome === 'not_done') return 0;
  return known(result.rpe) ? result.minutes * result.rpe : null;
};

// Desde el día de la sesión se puede contar cómo salió.
export const isDue = (session, today = localDay(Date.now())) => localDay(session.date) <= today;

// Media diaria ÷ desviación estándar (muestral). `null`: no se puede calcular, los días son todos iguales.
export function monotony(loads) {
  if (loads.length < 2) return null;
  const mean = loads.reduce((sum, load) => sum + load, 0) / loads.length;
  const variance = loads.reduce((sum, load) => sum + (load - mean) ** 2, 0) / (loads.length - 1);
  return variance ? mean / Math.sqrt(variance) : null;
}

function summary(days, sessions, loadOf) {
  const loads = sessions.map((session) => ({ day: session.day, load: loadOf(session) }));
  const byDay = Object.fromEntries(
    days.map((day) => {
      const own = loads.filter((item) => item.day === day.date && known(item.load));
      return [day.date, own.length ? own.reduce((sum, item) => sum + item.load, 0) : null];
    })
  );
  const count = loads.filter((item) => known(item.load)).length;
  const complete = count > 0 && count === loads.length;
  const total = count ? loads.reduce((sum, item) => sum + (item.load || 0), 0) : null;
  // El descanso cuenta como 0. El partido no es un descanso y su carga no se registra: ese día queda por fuera.
  const counted = days.filter((day) => day.matchOffset !== 0 || known(byDay[day.date]));
  const value = complete ? monotony(counted.map((day) => byDay[day.date] || 0)) : null;
  return { byDay, count, complete, total, monotony: value, strain: value === null ? null : total * value };
}

// `week`: como la entrega la API, con sus días y sus sesiones.
export function weekLoad({ days, sessions }) {
  const planned = summary(days, sessions, plannedLoad);
  const real = summary(days, sessions, realLoad);
  return {
    planned,
    real,
    sessions: sessions.length,
    days: days.map((day) => ({
      date: day.date,
      isMatch: day.matchOffset === 0,
      planned: planned.byDay[day.date],
      real: real.byDay[day.date],
    })),
  };
}
