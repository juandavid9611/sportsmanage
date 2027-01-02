import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM necesita la extensión (este archivo corre con `node --test`, no con Vite).
/* eslint-disable import/extensions */
import { isDay, addDays, mondayOf, countDays, checkWeek, suggestDays } from './training-week.js';

const week = (offsets) => offsets.map((matchOffset, i) => ({ date: addDays('2027-01-11', i), matchOffset }));
const NORMAL = week([1, 2, -4, -3, -2, -1, 0]);

test('fechas: lunes de la semana, sumar días y validar', () => {
  assert.equal(mondayOf('2027-01-17'), '2027-01-11');
  assert.equal(mondayOf('2027-01-11'), '2027-01-11');
  assert.equal(addDays('2026-12-31', 1), '2027-01-01');
  assert.equal(countDays('2027-01-11', '2027-01-17'), 7);
  assert.deepEqual(['2027-02-30', '2027-1-2', '', null, '2027-01-02'].map(isDay), [false, false, false, false, true]);
});

test('con partido, los días dependen de la distancia al partido', () => {
  assert.deepEqual(suggestDays(NORMAL, 2), ['2027-01-13', '2027-01-15']);
  assert.deepEqual(suggestDays(NORMAL, 3), ['2027-01-13', '2027-01-14', '2027-01-16']);
  assert.deepEqual(suggestDays(NORMAL, 4), ['2027-01-13', '2027-01-14', '2027-01-15', '2027-01-16']);
  assert.equal(suggestDays(NORMAL, 5)[0], '2027-01-12'); // completa sin usar el día después del partido
});

test('sin partido, los reparte en la semana', () => {
  const none = week([null, null, null, null, null, null, null]);
  assert.deepEqual(suggestDays(none, 2), ['2027-01-12', '2027-01-14']);
  assert.deepEqual(suggestDays(none, 3), ['2027-01-11', '2027-01-13', '2027-01-15']);
});

test('con dos partidos o pocos días nunca propone un día de partido ni repite', () => {
  const two = week([1, -1, 0, 1, -2, -1, 0]);
  [2, 3, 4, 5].forEach((size) => {
    const days = suggestDays(two, size);
    assert.equal(new Set(days).size, size);
    assert.ok(!days.includes('2027-01-13') && !days.includes('2027-01-17'));
  });
  assert.equal(suggestDays(week([-2, -1, 0]), 5).length, 2);
});

test('lo que bloquea la entrega y lo que solo se sugiere', () => {
  const session = { id: 's', title: 'Fuerza', date: '2027-01-12T23:00:00Z', exercises: [{ name: 'Rondo', durationMinutes: 10 }] };
  const keys = (list) => list.map((item) => item.key);
  assert.deepEqual(checkWeek({ objective: 'x', sessions: [session] }), { errors: [], hints: [] });
  assert.deepEqual(keys(checkWeek({ sessions: [] }).errors), ['training_week_check_no_sessions']);
  const empty = checkWeek({ objective: 'x', sessions: [{ ...session, exercises: [] }] });
  assert.deepEqual(keys(empty.errors), ['training_week_check_no_exercises']);
  const moved = checkWeek({ objective: '', sessions: [{ ...session, eventStart: '2027-01-13T23:00:00+00:00' }] });
  assert.deepEqual(keys(moved.hints), ['training_week_check_event_moved', 'training_week_check_no_objective']);
  assert.deepEqual(checkWeek({ objective: 'x', sessions: [{ ...session, eventStart: '2027-01-12T23:00:00+00:00' }] }).hints, []);
});
