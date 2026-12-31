import test from 'node:test';
import assert from 'node:assert/strict';

// Ejecutar con: node --test src/layouts/nav-filter.test.js
/* eslint-disable import/extensions */
import { filterNav } from './nav-filter.js';

const base = { accountType: 'club', isFinanceAdmin: false, role: 'user' };

const nav = [
  { subheader: 'Admin', items: [{ title: 'Usuarios', roles: ['admin'] }] },
  {
    subheader: 'Deportiva',
    items: [
      {
        title: 'Competencia',
        children: [
          { title: 'Torneos del Club', clubOnly: true },
          { title: 'Torneos', tournamentOnly: true },
        ],
      },
    ],
  },
];

test('un pilar cuyos ítems son solo para admin no se muestra a un jugador', () => {
  const out = filterNav(nav, base);
  assert.deepEqual(out.map((g) => g.subheader), ['Deportiva']);
});

test('el admin ve el pilar de administración', () => {
  const out = filterNav(nav, { ...base, role: 'admin' });
  assert.deepEqual(out.map((g) => g.subheader), ['Admin', 'Deportiva']);
});

test('los hijos se filtran por tipo de cuenta', () => {
  const club = filterNav(nav, base)[0].items[0].children.map((c) => c.title);
  assert.deepEqual(club, ['Torneos del Club']);
  const tournament = filterNav(nav, { ...base, accountType: 'tournament' })[0].items[0].children.map((c) => c.title);
  assert.deepEqual(tournament, ['Torneos']);
});

test('un padre sin hijos visibles desaparece', () => {
  const only = [{ subheader: 'X', items: [{ title: 'P', children: [{ title: 'h', financeAdmin: true }] }] }];
  assert.deepEqual(filterNav(only, base), []);
  assert.equal(filterNav(only, { ...base, isFinanceAdmin: true })[0].items[0].children.length, 1);
});

test('sin rol conocido no se oculta nada por rol', () => {
  const out = filterNav(nav, { ...base, role: undefined });
  assert.deepEqual(out.map((g) => g.subheader), ['Admin', 'Deportiva']);
});

test('Planificación depende del rol en la categoría', () => {
  const planning = [
    {
      subheader: 'Planificación',
      items: [
        { title: 'Por revisar', planning: 'reviewer' },
        { title: 'Semana', planning: 'staff' },
      ],
    },
    { subheader: 'Deportiva', items: [{ title: 'Sesiones', planning: 'player' }] },
  ];
  const titles = (workspaceRole) =>
    filterNav(planning, { ...base, workspaceRole }).flatMap((group) => group.items.map((item) => item.title));
  assert.deepEqual(titles('admin'), ['Por revisar', 'Semana']);
  assert.deepEqual(titles('coach'), ['Semana']);
  assert.deepEqual(titles('user'), ['Sesiones']);
  assert.deepEqual(titles(undefined), []);
});
