/* eslint-disable import/extensions */
// Divide y revisa la temporada (macrociclo). Funciones puras, para probarlas con `node --test`.
// Un bloque es { id, type, startDate, endDate, ... } con las dos fechas incluidas ('YYYY-MM-DD').
import { addDays, mondayOf, countDays } from './training-week.js';

export const MESOCYCLE_DAYS = { min: 7, max: 84 };
export const PERIOD_DAYS = { min: 7, max: 550 };
// Lo habitual; por fuera solo se avisa.
export const USUAL_WEEKS = { min: 2, max: 8 };
export const CONTENTS = ['tactical', 'technical', 'physical', 'psychological', 'setPieces'];

const LONG_BREAK_WEEKS = 5; // sin partidos: otra preparación, para un segundo pico
const TRANSITION_WEEKS = 3;
const MESOCYCLE_WEEKS = 4;

// Las semanas de lunes a domingo entre dos fechas. La primera y la última pueden ser más cortas.
export function weeksOf(startDate, endDate) {
  const weeks = [];
  for (let monday = mondayOf(startDate); monday <= endDate; monday = addDays(monday, 7)) {
    const sunday = addDays(monday, 6);
    weeks.push({
      monday,
      startDate: monday < startDate ? startDate : monday,
      endDate: sunday > endDate ? endDate : sunday,
    });
  }
  return weeks;
}

// Un pedazo de semana al principio o al final se une a la semana de al lado: ningún bloque puede ser tan corto.
function wholeWeeks(startDate, endDate) {
  const weeks = weeksOf(startDate, endDate);
  if (weeks.length > 1 && countDays(weeks[0].startDate, weeks[0].endDate) < 7) {
    const [short] = weeks.splice(0, 1);
    weeks[0] = { ...weeks[0], startDate: short.startDate };
  }
  if (weeks.length > 1 && countDays(weeks.at(-1).monday, weeks.at(-1).endDate) < 7) {
    const short = weeks.pop();
    weeks[weeks.length - 1] = { ...weeks.at(-1), endDate: short.endDate };
  }
  return weeks;
}

function periodByWeek(weeks, matches) {
  const count = weeks.length;
  const played = weeks.map((week) =>
    matches.some((match) => match.date >= week.startDate && match.date <= week.endDate)
  );
  const first = played.indexOf(true);
  if (first < 0) {
    const preparation = count >= 4 ? Math.round(count / 4) : 0;
    const transition = count >= 12 ? 2 : 0;
    return weeks.map((_, i) => {
      if (i < preparation) return preparation >= 4 && i < preparation / 2 ? 'general' : 'specific';
      return i >= count - transition ? 'transition' : 'competitive';
    });
  }
  const last = played.lastIndexOf(true);
  const types = weeks.map((_, i) => {
    if (i < first) return first >= 4 && i < first / 2 ? 'general' : 'specific';
    if (i <= last) return 'competitive';
    // Falta mucho después del último partido: lo más seguro es que el calendario esté incompleto.
    return count - 1 - last <= 2 * TRANSITION_WEEKS || i >= count - TRANSITION_WEEKS
      ? 'transition'
      : 'competitive';
  });
  let start = first;
  for (let i = first + 1; i <= last; i += 1) {
    if (played[i]) {
      if (i - start - 1 >= LONG_BREAK_WEEKS) types.fill('specific', start + 1, i);
      start = i;
    }
  }
  return types;
}

const MESOCYCLE_OF = {
  specific: 'precompetitive',
  competitive: 'competitive',
  transition: 'recovery',
};

// Una primera división según las fechas y los partidos, para ajustarla después.
// `newId()` y `nameOf(type, number)` los pone la pantalla.
export function proposeSeason({ startDate, endDate, matches = [], newId, nameOf }) {
  const weeks = wholeWeeks(startDate, endDate);
  const types = periodByWeek(weeks, matches);
  const periods = [];
  types.forEach((type, i) => {
    if (periods.at(-1)?.type === type) periods.at(-1).weeks.push(weeks[i]);
    else periods.push({ type, weeks: [weeks[i]] });
  });

  const numbers = {};
  const mesocycles = periods.flatMap((period, index) => {
    const count = Math.max(1, Math.round(period.weeks.length / MESOCYCLE_WEEKS));
    return Array.from({ length: count }, (_, i) => {
      const own = period.weeks.slice(
        Math.round((i * period.weeks.length) / count),
        Math.round(((i + 1) * period.weeks.length) / count)
      );
      const type = MESOCYCLE_OF[period.type] || (index + i === 0 ? 'introductory' : 'development');
      numbers[type] = (numbers[type] || 0) + 1;
      return {
        id: newId(),
        type,
        name: nameOf(type, numbers[type]),
        startDate: own[0].startDate,
        endDate: own.at(-1).endDate,
      };
    });
  });
  return {
    mesocycles,
    periods: periods.map(({ type, weeks: own }) => ({
      id: newId(),
      type,
      startDate: own[0].startDate,
      endDate: own.at(-1).endDate,
    })),
  };
}

// ----------------------------------------------------------------------

const EDITABLE = ['draft', 'rejected'];
// Un mesociclo entregado o aprobado no se mueve; los períodos no tienen estado.
export const isLocked = (block) => !!block.status && !EDITABLE.includes(block.status);

const clamp = (day, min, max) => {
  if (day < min) return min;
  return day > max ? max : day;
};

// Mueve al `day` el corte entre el bloque `index` y el siguiente. Devuelve los mismos bloques si no se puede.
export function moveCut(blocks, index, day, { min, max } = MESOCYCLE_DAYS) {
  const [left, right] = [blocks[index], blocks[index + 1]];
  if (!left || !right || isLocked(left) || isLocked(right)) return blocks;
  const longest = addDays(left.startDate, max);
  const shortest = addDays(right.endDate, 1 - max);
  const from = [addDays(left.startDate, min), shortest].sort().at(-1);
  const to = [addDays(right.endDate, 1 - min), longest].sort()[0];
  if (from > to) return blocks;
  const cut = clamp(day, from, to);
  if (cut === right.startDate && addDays(left.endDate, 1) === cut) return blocks;
  return blocks.map((block, i) => {
    if (i === index) return { ...block, endDate: addDays(cut, -1) };
    return i === index + 1 ? { ...block, startDate: cut } : block;
  });
}

export const canSplit = (block) =>
  !isLocked(block) && countDays(block.startDate, block.endDate) >= 2 * MESOCYCLE_DAYS.min;

// Parte un bloque por la mitad, un lunes si se puede. `extra`: lo propio del bloque nuevo (id, nombre).
export function splitBlock(blocks, id, extra) {
  return blocks.flatMap((block) => {
    if (block.id !== id || !canSplit(block)) return [block];
    const days = countDays(block.startDate, block.endDate);
    const middle = addDays(block.startDate, Math.ceil(days / 2));
    const monday = mondayOf(middle);
    const fits = (day) => day >= addDays(block.startDate, 7) && day <= addDays(block.endDate, -6);
    const cut = fits(monday)
      ? monday
      : clamp(middle, addDays(block.startDate, 7), addDays(block.endDate, -6));
    return [
      { ...block, endDate: addDays(cut, -1) },
      { type: block.type, startDate: cut, endDate: block.endDate, ...extra },
    ];
  });
}

// Quita un bloque; el de antes (o el de después) toma sus días, si cabe y no está bloqueado.
export function removeBlock(blocks, id, limits = MESOCYCLE_DAYS) {
  const index = blocks.findIndex((block) => block.id === id);
  if (index < 0 || isLocked(blocks[index])) return blocks;
  const gone = blocks[index];
  const rest = blocks.filter((block) => block.id !== id);
  const fits = (start, end) => countDays(start, end) <= limits.max;
  const [before, after] = [blocks[index - 1], blocks[index + 1]];
  if (before && !isLocked(before) && fits(before.startDate, gone.endDate))
    return rest.map((block) => (block === before ? { ...block, endDate: gone.endDate } : block));
  if (after && !isLocked(after) && fits(gone.startDate, after.endDate))
    return rest.map((block) => (block === after ? { ...block, startDate: gone.startDate } : block));
  return rest;
}

// Cuando cambian las fechas de la temporada: recorta lo que queda por fuera y estira hasta los bordes que tocaba.
export function fitBlocks(blocks, before, after, limits = MESOCYCLE_DAYS) {
  const fitted = blocks
    .filter((block) => block.endDate >= after.startDate && block.startDate <= after.endDate)
    .map((block) => ({
      ...block,
      startDate:
        block.startDate < after.startDate || block.startDate === before.startDate
          ? after.startDate
          : block.startDate,
      endDate:
        block.endDate > after.endDate || block.endDate === before.endDate
          ? after.endDate
          : block.endDate,
    }));
  // Lo que quedó de menos de una semana pasa al de al lado; lo que quedó muy largo no se estira.
  return fitted
    .reduce(
      (list, block) =>
        countDays(block.startDate, block.endDate) < limits.min
          ? removeBlock(list, block.id, limits)
          : list,
      fitted
    )
    .map((block) => {
      if (countDays(block.startDate, block.endDate) <= limits.max) return block;
      const old = blocks.find((item) => item.id === block.id);
      return {
        ...block,
        startDate: clamp(old.startDate, after.startDate, after.endDate),
        endDate: clamp(old.endDate, after.startDate, after.endDate),
      };
    });
}

// ----------------------------------------------------------------------

export const blockAt = (blocks, day) =>
  blocks.find((block) => block.startDate <= day && day <= block.endDate) || null;

// Del plan de una persona, el que cubre ese día.
export const seasonAt = (plans, userId, day) =>
  blockAt(
    plans.filter((plan) => plan.createdBy === userId),
    day
  );

const WAVE = ['medium', 'high', 'high', 'low'];

// Una carga por semana: sube y descansa en la última. Solo una sugerencia.
export function suggestLoads(type, count) {
  if (type === 'recovery') return Array(count).fill('low');
  if (count < 3) return Array(count).fill('medium');
  return Array.from({ length: count }, (_, i) => {
    if (i === count - 1) return 'low';
    if (type === 'introductory' && i === 0) return 'low';
    return i === 0 ? 'medium' : WAVE[i % 4];
  });
}

export const contentTotal = (content) =>
  CONTENTS.reduce((total, key) => total + (Number(content?.[key]) || 0), 0);

// Lo que conviene mirar antes de entregar. `errors` no deja entregar; `hints` son solo sugerencias.
export function checkSeason(plan) {
  const errors = [];
  const hints = [];
  if (!plan.mesocycles.length) errors.push({ key: 'season_check_no_mesocycles' });
  if (!plan.objectives.some((item) => item.text?.trim()))
    errors.push({ key: 'season_check_no_objectives' });
  if (!plan.trainingDays.length) hints.push({ key: 'season_check_no_days' });
  if (!Object.values(plan.principles).some((text) => text?.trim()))
    hints.push({ key: 'season_check_no_model' });
  if (plan.objectives.some((item) => item.text?.trim() && !item.target?.trim()))
    hints.push({ key: 'season_check_no_target' });
  if (!plan.periods.length) hints.push({ key: 'season_check_no_periods' });
  if (!plan.evaluationDates.length) hints.push({ key: 'season_check_no_evaluations' });
  plan.mesocycles.forEach((block) => {
    const weeks = Math.round(countDays(block.startDate, block.endDate) / 7);
    if (weeks < USUAL_WEEKS.min || weeks > USUAL_WEEKS.max)
      hints.push({
        key: 'season_check_unusual_length',
        name: block.name,
        count: weeks,
        id: block.id,
      });
  });
  return { errors, hints };
}

export function checkMesocycle(block) {
  const errors = [];
  const hints = [];
  if (!block.objective?.trim()) errors.push({ key: 'season_check_no_objective' });
  if (!block.principles?.trim()) hints.push({ key: 'season_check_no_principles' });
  const total = contentTotal(block.content);
  if (total && total !== 100) hints.push({ key: 'season_check_content_total', count: total });
  if (!block.loads.some(Boolean)) hints.push({ key: 'season_check_no_loads' });
  return { errors, hints };
}

// Lo siguiente que le conviene hacer al entrenador hoy. `weeks`: sus semanas alrededor de hoy.
export function nextStep({ plan, weeks, today }) {
  if (!plan) return { key: 'create' };
  if (plan.status === 'rejected') return { key: 'fix_season' };
  const returned = plan.mesocycles.find((block) => block.status === 'rejected');
  if (returned) return { key: 'fix_mesocycle', mesocycle: returned };
  if (!plan.mesocycles.length) return { key: 'divide' };
  if (plan.status === 'draft') return { key: 'submit_season' };
  // Desde el viernes ya se piensa en la semana que viene.
  // Si la temporada está por empezar, cuenta su primera semana.
  const coming = mondayOf(addDays(today, 3));
  const near = coming > today ? coming : today;
  const day = near < plan.startDate && plan.startDate <= addDays(today, 10) ? plan.startDate : near;
  const monday = mondayOf(day);
  const mesocycle = blockAt(plan.mesocycles, clamp(day, plan.startDate, plan.endDate));
  if (mesocycle?.status === 'draft') return { key: 'plan_mesocycle', mesocycle };
  if (day < plan.startDate || day > plan.endDate) return { key: 'ready' };
  const week = weeks.find((item) => item.startDate <= addDays(monday, 6) && item.endDate >= day);
  if (!week) return { key: 'plan_week', monday };
  return ['draft', 'rejected'].includes(week.status)
    ? { key: 'submit_week', monday, week }
    : { key: 'ready' };
}

// The months the season touches, cut to its dates.
export function monthsOf(startDate, endDate) {
  const months = [];
  for (let first = startDate; first <= endDate; ) {
    const [year, month] = first.split('-').map(Number);
    const next = `${month === 12 ? year + 1 : year}-${String(month === 12 ? 1 : month + 1).padStart(2, '0')}-01`;
    months.push({ startDate: first, endDate: next > endDate ? endDate : addDays(next, -1) });
    first = next;
  }
  return months;
}
