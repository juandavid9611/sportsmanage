// El reloj del modo cancha: series de trabajo con pausas. Sin dependencias, para probarlo con `node --test`.
// El tiempo sale de la hora del teléfono y no de contar segundos: sigue bien si la pantalla se apaga o se recarga.
// plan: { sets, work, rest } en segundos. timer: { elapsed, skipped, startedAt }; `startedAt` en ms, null en pausa.

export const LIMITS = { sets: [1, 20], work: [5, 5400], rest: [0, 900] };
export const NEW_TIMER = { elapsed: 0, skipped: 0, startedAt: null };
const DEFAULT_MINUTES = 10;
const FIRST_REST = 60;

const clamp = (name, value) => Math.min(LIMITS[name][1], Math.max(LIMITS[name][0], value));

export const planOf = (exercise) => ({
  sets: 1,
  rest: 0,
  work: clamp('work', (Number(exercise.durationMinutes) || DEFAULT_MINUTES) * 60),
});

export const totalOf = ({ sets, work, rest }) => sets * work + (sets - 1) * rest;

// Partir el ejercicio en series reparte su tiempo, mientras nadie haya puesto a mano cuánto dura cada una (`fixed`).
export function withSets(plan, value) {
  const sets = clamp('sets', value);
  if (plan.fixed || sets === plan.sets) return { ...plan, sets };
  const rest = plan.sets === 1 && !plan.rest ? FIRST_REST : plan.rest;
  const share = (totalOf(plan) - (sets - 1) * rest) / sets;
  return { sets, rest: sets === 1 ? 0 : rest, work: clamp('work', Math.max(30, Math.round(share / 5) * 5)) };
}

const stepOf = (name, value) => {
  if (name === 'rest') return 15;
  if (value < 60) return 5;
  if (value < 180) return 15;
  return value < 600 ? 30 : 60;
};

export function withTime(plan, name, direction) {
  const value = plan[name];
  // Al bajar cuenta el tramo de abajo: de 3:00 se pasa a 2:45.
  const step = stepOf(name, direction < 0 ? value - 1 : value);
  return { ...plan, [name]: clamp(name, value + direction * step), ...(name === 'work' && { fixed: true }) };
}

// Dónde va: { kind: 'work' | 'rest' | 'done', set, left, length }.
export function phaseAt(plan, seconds) {
  const { sets, work, rest } = plan;
  if (seconds >= totalOf(plan)) return { kind: 'done', set: sets, left: 0, length: 0 };
  const index = Math.floor(seconds / (work + rest));
  const inside = seconds - index * (work + rest);
  return inside < work
    ? { kind: 'work', set: index + 1, left: work - inside, length: work }
    : { kind: 'rest', set: index + 1, left: work + rest - inside, length: rest };
}

export const isRunning = (timer) => !!timer?.startedAt;

export const secondsOf = (timer, plan, now) =>
  Math.min(totalOf(plan), timer.elapsed + (timer.startedAt ? Math.max(0, now - timer.startedAt) / 1000 : 0));

export const startTimer = (timer, now) => ({ ...timer, startedAt: now });
export const pauseTimer = (timer, plan, now) => ({ ...timer, elapsed: secondsOf(timer, plan, now), startedAt: null });

// Pasa a lo que sigue (la pausa o la otra serie). Lo saltado no cuenta como entrenado.
export function skipPhase(timer, plan, now) {
  const seconds = secondsOf(timer, plan, now);
  const { left } = phaseAt(plan, seconds);
  return { elapsed: seconds + left, skipped: timer.skipped + left, startedAt: timer.startedAt && now };
}

// Minutos del reloj en todos los ejercicios; null si en alguno no se usó y la suma no diría cuánto se entrenó.
export function timedMinutes(rows, now) {
  const seconds = rows.map(({ timer, plan }) => (timer ? secondsOf(timer, plan, now) - timer.skipped : 0));
  if (!rows.length || seconds.some((value) => value < 1)) return null;
  return Math.max(1, Math.round(seconds.reduce((sum, value) => sum + value, 0) / 60));
}

export function clockText(seconds) {
  const whole = Math.ceil(seconds - 0.001);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}
