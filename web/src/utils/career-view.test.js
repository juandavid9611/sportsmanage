import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  careerCsv,
  careerDate,
  scoreLabel,
  seasonsLabel,
  defaultStaff,
  careerFileName,
  hasCoachCareer,
  hasPlayerCareer,
} from './career-view.js';
/* eslint-enable import/extensions */

const LABELS = {
  noCompetition: 'Amistosos',
  starter: 'Titular',
  sub: 'Suplente',
  calledUp: 'Convocado',
  notCalledUp: 'No convocado',
  yes: 'Sí',
  results: { win: 'G', draw: 'E', loss: 'P' },
  headers: { player: ['Torneo', 'x'], coach: ['Torneo DT'] },
};

const CAREER = {
  roles: ['user'],
  player: {
    totals: { matchesPlayed: 2, calledUp: 2, competitions: 1 },
    competitions: [
      {
        competitionId: 'c1',
        name: 'Liga, Bogotá',
        category: 'Sub-15',
        workspaceName: 'Sub-15',
        matches: [
          {
            startAt: '2026-11-20T05:00:00+00:00',
            opponent: 'Rival "A"',
            goalsFor: 2,
            goalsAgainst: 1,
            result: 'win',
            calledUp: true,
            lineupStatus: 'starter',
            minutes: 70,
            goals: 1,
            assists: 0,
            mvp: true,
            yellowCard: false,
            redCard: false,
          },
        ],
      },
    ],
  },
  coach: { totals: { matches: 0 }, competitions: [] },
};

test('tabs: coach role or coached matches; player with any record', () => {
  assert.equal(hasCoachCareer(CAREER), false);
  assert.equal(hasCoachCareer({ roles: ['coach'] }), true);
  assert.equal(hasCoachCareer({ roles: [], coach: { totals: { matches: 1 } } }), true);
  assert.equal(hasPlayerCareer(CAREER), true);
  assert.equal(hasPlayerCareer({}), false);
});

test('dates are club-local and scores need both sides', () => {
  assert.equal(careerDate('2026-11-20T03:00:00+00:00'), '2026-11-19');
  assert.equal(careerDate(null), '');
  assert.equal(scoreLabel({ goalsFor: 0, goalsAgainst: 0 }), '0 - 0');
  assert.equal(scoreLabel({ goalsFor: null, goalsAgainst: null }), '');
});

test('seasons label', () => {
  assert.equal(seasonsLabel({ seasons: [2024, 2025, 2026] }), '2024 - 2026');
  assert.equal(seasonsLabel({ seasons: [2026] }), '2026');
  assert.equal(seasonsLabel({}), '');
});

test('default staff: only the creator, when they coach that workspace', () => {
  const users = [
    { id: 'a', memberships: [{ workspace_id: 'ws1', role: 'coach' }] },
    { id: 'b', memberships: [{ workspace_id: 'ws1', role: 'coach', status: 'inactive' }] },
    { id: 'c', memberships: [{ workspace_id: 'ws2', role: 'coach' }] },
    { id: 'd', memberships: [{ workspace_id: 'ws1', role: 'user' }] },
  ];
  assert.deepEqual(defaultStaff(users, 'ws1', 'a'), ['a']);
  assert.deepEqual(defaultStaff(users, 'ws1', 'b'), []);
  assert.deepEqual(defaultStaff(users, 'ws1', 'c'), []);
  assert.deepEqual(defaultStaff(users, 'ws1', 'd'), []);
  assert.deepEqual(defaultStaff(users, null, 'a'), []);
});

test('csv neutralises formulas in text cells, not in numbers', () => {
  const evil = {
    ...CAREER,
    player: {
      ...CAREER.player,
      competitions: [
        {
          ...CAREER.player.competitions[0],
          name: '@SUM(A1)',
          matches: [{ ...CAREER.player.competitions[0].matches[0], opponent: '=1+1', minutes: -0 }],
        },
      ],
    },
  };
  const line = careerCsv(evil, LABELS).split('\n')[1];
  assert.ok(line.startsWith("'@SUM(A1),"));
  assert.ok(line.includes(",'=1+1,"));
  assert.ok(line.includes(',Titular,0,'));
  const cr = careerCsv(
    { player: { competitions: [{ name: '+cmd|x\r', matches: [{ opponent: '-2' }] }] } },
    LABELS
  ).split('\n')[1];
  assert.ok(cr.startsWith(`"'+cmd|x\r",`));
  assert.ok(cr.includes(",'-2,"));
});

test('csv quotes cells and skips the coach block when empty', () => {
  const csv = careerCsv(CAREER, LABELS).split('\n');
  assert.equal(csv.length, 2);
  assert.equal(
    csv[1],
    '"Liga, Bogotá",Sub-15,Sub-15,2026-11-20,"Rival ""A""",2 - 1,G,Titular,70,1,0,Sí,,'
  );
  const withCoach = careerCsv(
    {
      ...CAREER,
      coach: {
        competitions: [{ name: null, matches: [{ startAt: null, opponent: 'X', result: null }] }],
      },
    },
    LABELS
  ).split('\n');
  assert.deepEqual(withCoach.slice(2), ['', 'Torneo DT', 'Amistosos,,,,X,,']);
});

test('file name is ascii', () => {
  assert.equal(careerFileName('José Pérez Ñ.', 'pdf'), 'trayectoria_Jose_Perez_N.pdf');
  assert.equal(careerFileName('', 'csv'), 'trayectoria.csv');
});
