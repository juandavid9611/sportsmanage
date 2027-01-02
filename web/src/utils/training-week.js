// Fechas y sugerencias de la semana de entrenamiento. Sin dependencias, para probarlo con `node --test`.
// Los días viajan como 'YYYY-MM-DD'; se calculan a mediodía UTC para que ningún cambio de hora los mueva.

const DAY_MS = 24 * 60 * 60 * 1000;
const toTime = (day) => Date.parse(`${day}T12:00:00Z`);
const fromTime = (time) => new Date(time).toISOString().slice(0, 10);

export const DEFAULT_HOUR = '18:00';
export const TEMPLATE_SIZES = [2, 3, 4, 5];

export const isDay = (value) =>
  /^\d{4}-\d{2}-\d{2}$/.test(value || '') && !Number.isNaN(toTime(value)) && fromTime(toTime(value)) === value;

export const addDays = (day, amount) => fromTime(toTime(day) + amount * DAY_MS);

export const countDays = (start, end) => Math.round((toTime(end) - toTime(start)) / DAY_MS) + 1;

export function mondayOf(day) {
  const weekday = new Date(toTime(day)).getUTCDay();
  return addDays(day, -((weekday + 6) % 7));
}

// El día local de un momento ('2027-01-12T23:00:00Z' -> '2027-01-12' en Bogotá).
export function localDay(value) {
  const date = new Date(value);
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
}

export const atHour = (day, hour = DEFAULT_HOUR) => new Date(`${day}T${hour}:00`).toISOString();

// Días preferidos según la distancia al partido: la sesión más lejana lleva la carga principal.
const BY_MATCH = { 2: [-4, -2], 3: [-4, -3, -1], 4: [-4, -3, -2, -1], 5: [-5, -4, -3, -2, -1] };
// Sin partido: repartidos, de lunes (0) a viernes (4).
const BY_WEEKDAY = { 2: [1, 3], 3: [0, 2, 4], 4: [0, 1, 3, 4], 5: [0, 1, 2, 3, 4] };

const weekdayOf = (day) => (new Date(toTime(day)).getUTCDay() + 6) % 7;

// Qué días entrenar, de `size` sesiones. `days`: el calendario de la API. Nunca propone un día de partido.
export function suggestDays(days, size) {
  const free = days.filter((day) => day.matchOffset !== 0);
  const hasMatch = days.some((day) => day.matchOffset !== null && day.matchOffset <= 0);
  const preferred = free.filter((day) =>
    hasMatch ? BY_MATCH[size].includes(day.matchOffset) : BY_WEEKDAY[size].includes(weekdayOf(day.date))
  );
  // Con dos partidos un mismo MD-n se repite: se queda el último, el más cercano al partido principal.
  const chosen = new Map(preferred.map((day) => [hasMatch ? day.matchOffset : day.date, day.date]));
  const picked = [...chosen.values()].slice(-size);
  // Si la semana es corta, completa con los otros días; el día siguiente al partido queda de último.
  const rest = free
    .filter((day) => !picked.includes(day.date))
    .sort((a, b) => (a.matchOffset === 1) - (b.matchOffset === 1) || b.date.localeCompare(a.date));
  return [...picked, ...rest.slice(0, size - picked.length).map((day) => day.date)].sort();
}

export const sessionMinutes = (session) =>
  (session.exercises || []).reduce((total, exercise) => total + (Number(exercise.durationMinutes) || 0), 0);

// Lo que conviene mirar antes de entregar. `errors` no deja entregar; `hints` son solo sugerencias.
export function checkWeek(week) {
  const errors = [];
  const hints = [];
  if (!week.sessions.length) errors.push({ key: 'training_week_check_no_sessions' });
  week.sessions.forEach((session) => {
    if (!session.exercises?.some((exercise) => exercise.name?.trim()))
      errors.push({ key: 'training_week_check_no_exercises', title: session.title, sessionId: session.id });
    else if (!sessionMinutes(session))
      hints.push({ key: 'training_week_check_no_minutes', title: session.title, sessionId: session.id });
    if (session.eventStart && new Date(session.eventStart).getTime() !== new Date(session.date).getTime())
      hints.push({ key: 'training_week_check_event_moved', title: session.title, sessionId: session.id });
  });
  if (!week.objective?.trim()) hints.push({ key: 'training_week_check_no_objective' });
  return { errors, hints };
}
