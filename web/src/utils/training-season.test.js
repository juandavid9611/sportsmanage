/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { addDays, countDays } from './training-week.js';
import {
  weeksOf,
  moveCut,
  monthsOf,
  nextStep,
  fitBlocks,
  splitBlock,
  checkSeason,
  removeBlock,
  suggestLoads,
  proposeSeason,
  checkMesocycle,
} from './training-season.js';

const propose = (startDate, endDate, dates = []) => {
  let id = 0;
  return proposeSeason({
    startDate,
    endDate,
    matches: dates.map((date) => ({ date })),
    newId: () => {
      id += 1;
      return `b${id}`;
    },
    nameOf: (type, n) => `${type} ${n}`,
  });
};
const every = (start, count) => Array.from({ length: count }, (_, i) => addDays(start, i * 7));
const isWhole = (blocks, start, end) => {
  assert.equal(blocks[0].startDate, start);
  assert.equal(blocks.at(-1).endDate, end);
  blocks
    .slice(1)
    .forEach((block, i) => assert.equal(block.startDate, addDays(blocks[i].endDate, 1)));
};

test('las semanas van de lunes a domingo y se recortan en los bordes', () => {
  const weeks = weeksOf('2027-01-13', '2027-01-26');
  assert.deepEqual(
    weeks.map((w) => [w.startDate, w.endDate]),
    [
      ['2027-01-13', '2027-01-17'],
      ['2027-01-18', '2027-01-24'],
      ['2027-01-25', '2027-01-26'],
    ]
  );
});

test('con partidos: preparación, competencia y transición', () => {
  // 8 semanas antes del primer partido, 12 partidos y 3 semanas después.
  const { periods, mesocycles } = propose('2027-01-04', '2027-06-13', every('2027-03-07', 12));
  assert.deepEqual(
    periods.map((p) => p.type),
    ['general', 'specific', 'competitive', 'transition']
  );
  isWhole(periods, '2027-01-04', '2027-06-13');
  isWhole(mesocycles, '2027-01-04', '2027-06-13');
  assert.equal(periods[2].startDate, '2027-03-01');
  assert.equal(mesocycles[0].type, 'introductory');
  assert.equal(mesocycles.filter((m) => m.type === 'competitive').length, 3);
  assert.equal(mesocycles.at(-1).type, 'recovery');
});

test('dos torneos con una pausa larga: se prepara dos veces', () => {
  const { periods } = propose('2027-01-04', '2027-11-28', [
    ...every('2027-02-07', 14),
    ...every('2027-07-18', 18),
  ]);
  assert.deepEqual(
    periods.map((p) => p.type),
    ['general', 'specific', 'competitive', 'specific', 'competitive', 'transition'].slice(
      periods.length === 5 ? 1 : 0
    )
  );
});

test('si solo está cargado el primer mes de partidos, el resto no se vuelve vacaciones', () => {
  const { periods } = propose('2027-01-04', '2027-11-28', every('2027-02-07', 4));
  const transition = periods.at(-1);
  assert.equal(transition.type, 'transition');
  assert.equal(countDays(transition.startDate, transition.endDate), 21);
});

test('cualquier rango da bloques que la API acepta', () => {
  for (let offset = 0; offset < 7; offset += 1)
    [14, 15, 20, 27, 40, 90, 200, 330, 400].forEach((days) => {
      const start = addDays('2027-01-04', offset);
      const end = addDays(start, days - 1);
      [[], [start], [end], every(addDays(start, 10), Math.floor((days - 10) / 7))].forEach(
        (dates) => {
          const { periods, mesocycles } = propose(start, end, dates);
          isWhole(periods, start, end);
          isWhole(mesocycles, start, end);
          mesocycles.forEach((m) => {
            const length = countDays(m.startDate, m.endDate);
            assert.ok(length >= 7 && length <= 84, `${start} ${days}: ${length}`);
          });
        }
      );
    });
});

const BLOCKS = [
  { id: 'a', type: 'development', startDate: '2027-01-04', endDate: '2027-01-31', status: 'draft' },
  { id: 'b', type: 'competitive', startDate: '2027-02-01', endDate: '2027-02-28', status: 'draft' },
  { id: 'c', type: 'recovery', startDate: '2027-03-01', endDate: '2027-03-14', status: 'approved' },
];
const dates = (blocks) => blocks.map((b) => [b.id, b.startDate, b.endDate]);

test('mover un corte cambia los dos vecinos y respeta la semana mínima y lo aprobado', () => {
  assert.deepEqual(dates(moveCut(BLOCKS, 0, '2027-01-18')).slice(0, 2), [
    ['a', '2027-01-04', '2027-01-17'],
    ['b', '2027-01-18', '2027-02-28'],
  ]);
  assert.equal(moveCut(BLOCKS, 0, '2026-01-01')[0].endDate, '2027-01-10');
  assert.equal(moveCut(BLOCKS, 0, '2028-01-01')[1].startDate, '2027-02-22');
  assert.equal(moveCut(BLOCKS, 1, '2027-02-15'), BLOCKS);
});

test('dividir y quitar no dejan huecos', () => {
  const split = splitBlock(BLOCKS, 'a', { id: 'n', name: 'Nuevo' });
  assert.deepEqual(dates(split).slice(0, 2), [
    ['a', '2027-01-04', '2027-01-17'],
    ['n', '2027-01-18', '2027-01-31'],
  ]);
  assert.deepEqual(dates(removeBlock(split, 'n')), dates(BLOCKS));
  assert.deepEqual(dates(removeBlock(BLOCKS, 'a'))[0], ['b', '2027-01-04', '2027-02-28']);
  assert.equal(removeBlock(BLOCKS, 'c'), BLOCKS);
  assert.equal(splitBlock(BLOCKS, 'c', { id: 'n' }).length, 3);
});

test('al cambiar las fechas de la temporada los bloques se ajustan', () => {
  const before = { startDate: '2027-01-04', endDate: '2027-03-14' };
  const open = BLOCKS.map((b) => ({ ...b, status: 'draft' }));
  assert.deepEqual(
    dates(fitBlocks(open, before, { startDate: '2027-01-11', endDate: '2027-03-28' })),
    [
      ['a', '2027-01-11', '2027-01-31'],
      ['b', '2027-02-01', '2027-02-28'],
      ['c', '2027-03-01', '2027-03-28'],
    ]
  );
  assert.deepEqual(
    dates(fitBlocks(open, before, { startDate: '2027-01-04', endDate: '2027-03-03' })).at(-1),
    ['b', '2027-02-01', '2027-03-03']
  );
});

test('las cargas suben y descansan al final', () => {
  assert.deepEqual(suggestLoads('development', 4), ['medium', 'high', 'high', 'low']);
  assert.deepEqual(suggestLoads('recovery', 2), ['low', 'low']);
  assert.equal(suggestLoads('competitive', 9).length, 9);
});

const PLAN = {
  startDate: '2027-01-04',
  endDate: '2027-03-14',
  status: 'approved',
  mesocycles: BLOCKS,
  periods: [],
  objectives: [],
  trainingDays: [],
  principles: {},
  evaluationDates: [],
};

test('lo que falta antes de entregar', () => {
  assert.deepEqual(
    checkSeason({ ...PLAN, mesocycles: [] }).errors.map((e) => e.key),
    ['season_check_no_mesocycles', 'season_check_no_objectives']
  );
  const ok = checkSeason({ ...PLAN, objectives: [{ text: 'Salir', target: '60 %' }] });
  assert.equal(ok.errors.length, 0);
  assert.equal(checkMesocycle({ objective: '', loads: [], content: {} }).errors.length, 1);
  const half = checkMesocycle({
    objective: 'x',
    principles: 'y',
    loads: ['low'],
    content: { tactical: 50 },
  });
  assert.deepEqual(half.hints, [{ key: 'season_check_content_total', count: 50 }]);
});

test('el próximo paso', () => {
  const at = (plan, today, weeks = []) => nextStep({ plan, weeks, today }).key;
  const approved = { ...PLAN, mesocycles: BLOCKS.map((b) => ({ ...b, status: 'approved' })) };
  assert.equal(at(null, '2027-01-05'), 'create');
  assert.equal(at({ ...PLAN, status: 'draft', mesocycles: [] }, '2027-01-05'), 'divide');
  assert.equal(at({ ...PLAN, status: 'draft' }, '2027-01-05'), 'submit_season');
  assert.equal(at({ ...PLAN, status: 'sent' }, '2027-01-05'), 'plan_mesocycle');
  assert.equal(at(approved, '2027-01-05'), 'plan_week');
  const week = { startDate: '2027-01-04', endDate: '2027-01-10', status: 'draft' };
  assert.equal(at(approved, '2027-01-05', [week]), 'submit_week');
  assert.equal(at(approved, '2027-01-05', [{ ...week, status: 'sent' }]), 'ready');
  // El viernes ya toca la semana siguiente.
  assert.equal(at(approved, '2027-01-08', [{ ...week, status: 'approved' }]), 'plan_week');
  assert.equal(nextStep({ plan: approved, weeks: [], today: '2027-01-08' }).monday, '2027-01-11');
  // Por empezar: su primera semana. Si falta mucho, nada.
  const later = { ...approved, startDate: '2027-01-08' };
  assert.equal(at(later, '2027-01-05'), 'plan_week');
  assert.equal(at(later, '2027-01-05', [week]), 'submit_week');
  assert.equal(at(later, '2026-12-01'), 'ready');
});

test('los meses se cortan en las fechas de la temporada', () => {
  assert.deepEqual(monthsOf('2027-11-20', '2028-01-05'), [
    { startDate: '2027-11-20', endDate: '2027-11-30' },
    { startDate: '2027-12-01', endDate: '2027-12-31' },
    { startDate: '2028-01-01', endDate: '2028-01-05' },
  ]);
});
