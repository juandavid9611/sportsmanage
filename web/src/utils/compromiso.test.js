import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { getLineupsByMatch, computeCompromisoStats } from './compromiso.js';

const entry = (id, called_up, lineup_status = '', minutes = 0) => ({
  roster_entry_id: id,
  called_up,
  lineup_status,
  minutes,
});

// ── getLineupsByMatch: "registrada" means a coach saved the call-up ──────────

test('a match is registered only when its lineup has saved_at', () => {
  const matches = [
    { id: 'm1', lineup: { saved_at: '2026-11-20T15:00:00Z', entries: [entry('r1', true, 'starter', 90)] } },
    { id: 'm2', lineup: { entries: [entry('r1', true)] } }, // call-up that only followed attendance
    { id: 'm3' }, // no lineup at all
    { id: 'm4', lineup: null },
  ];
  assert.deepEqual(Object.keys(getLineupsByMatch(matches)), ['m1']);
});

test('the registered lineup is returned as it is', () => {
  const lineup = { saved_at: '2026-11-20T15:00:00Z', entries: [entry('r1', true, 'sub', 20)] };
  assert.equal(getLineupsByMatch([{ id: 'm1', lineup }]).m1, lineup);
});

test('no matches (undefined, null or empty) gives no registered match', () => {
  assert.deepEqual(getLineupsByMatch(undefined), {});
  assert.deepEqual(getLineupsByMatch(null), {});
  assert.deepEqual(getLineupsByMatch([]), {});
});

// ── computeCompromisoStats ───────────────────────────────────────────────────

const roster = [{ id: 'r1' }, { id: 'r2' }, { id: 'r3' }];
const lineups = {
  m1: { saved_at: 't', entries: [entry('r1', true, 'starter', 90), entry('r2', true, 'sub', 30), entry('r3', false)] },
  m2: { saved_at: 't', entries: [entry('r1', true, 'sub', 15), entry('r2', false)] },
  m3: { saved_at: 't', entries: [entry('r1', true, 'starter', '45')] },
};

test('every player shares the same denominator: the registered matches', () => {
  const stats = computeCompromisoStats(roster, lineups);
  assert.ok(stats.every((s) => s.partidosRegistrados === 3));
});

test('starters, subs, played matches and minutes are counted per player', () => {
  const [r1, r2, r3] = computeCompromisoStats(roster, lineups);
  assert.deepEqual(
    { v: r1.vecesConvocado, t: r1.titulares, s: r1.suplentes, pj: r1.pj, min: r1.minutos },
    { v: 3, t: 2, s: 1, pj: 3, min: 150 } // minutes given as a string still add up
  );
  assert.deepEqual(
    { v: r2.vecesConvocado, t: r2.titulares, s: r2.suplentes, pj: r2.pj, min: r2.minutos },
    { v: 1, t: 0, s: 1, pj: 1, min: 30 }
  );
  assert.deepEqual(
    { v: r3.vecesConvocado, t: r3.titulares, s: r3.suplentes, pj: r3.pj, min: r3.minutos },
    { v: 0, t: 0, s: 0, pj: 0, min: 0 } // a player not called up (or in no entry) is all zeros
  );
});

test('compromiso is called-up matches over registered matches', () => {
  const [r1, r2, r3] = computeCompromisoStats(roster, lineups).map((s) => s.compromiso);
  assert.equal(r1, 1);
  assert.equal(r2, 1 / 3);
  assert.equal(r3, 0);
});

test('a call-up without a starter or sub status counts as called up but not as played', () => {
  const [r1] = computeCompromisoStats([{ id: 'r1' }], { m1: { saved_at: 't', entries: [entry('r1', true, '', 10)] } });
  assert.equal(r1.vecesConvocado, 1);
  assert.equal(r1.pj, 0);
  assert.equal(r1.minutos, 10);
});

test('only the codes starter and sub count: the old Spanish codes and typos give 0 starters and subs', () => {
  const [r1] = computeCompromisoStats([{ id: 'r1' }], {
    m1: { saved_at: 't', entries: [entry('r1', true, 'titular', 90)] },
    m2: { saved_at: 't', entries: [entry('r1', true, 'suplente', 90)] },
    m3: { saved_at: 't', entries: [entry('r1', true, 'Starter', 90)] },
  });
  assert.equal(r1.vecesConvocado, 3);
  assert.equal(r1.titulares, 0);
  assert.equal(r1.suplentes, 0);
});

test('with no registered match the denominator and compromiso are 0 (no division by zero)', () => {
  const stats = computeCompromisoStats(roster, {});
  assert.equal(stats.length, 3);
  assert.ok(stats.every((s) => s.partidosRegistrados === 0 && s.compromiso === 0 && s.vecesConvocado === 0));
});

test('a registered match whose lineup has no entries still counts in the denominator', () => {
  const [r1] = computeCompromisoStats([{ id: 'r1' }], { m1: { saved_at: 't' }, m2: { saved_at: 't', entries: [] } });
  assert.equal(r1.partidosRegistrados, 2);
  assert.equal(r1.compromiso, 0);
});

test('the full path: only saved matches enter the stats', () => {
  const matches = [
    { id: 'm1', lineup: { saved_at: 't', entries: [entry('r1', true, 'starter', 90)] } },
    { id: 'm2', lineup: { entries: [entry('r1', true, 'starter', 90)] } }, // not registered
  ];
  const [r1] = computeCompromisoStats([{ id: 'r1' }], getLineupsByMatch(matches));
  assert.equal(r1.partidosRegistrados, 1);
  assert.equal(r1.titulares, 1);
  assert.equal(r1.minutos, 90);
});
