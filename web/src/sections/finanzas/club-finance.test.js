import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  categoryName,
  ALL_CATEGORIES,
  filterByCategory,
  financeCategories,
  defaultCategoryId,
  isClubFinanceAdmin,
  replaceSelectionFor,
  changedQuantityLines,
} from './club-finance.js';
/* eslint-enable import/extensions */

const FEM = { id: 'ws_fem', name: 'Femenino' };
const MAS = { id: 'ws_mas', name: 'Masculino' };
const MASTER = { id: 'ws_master', name: 'Master' };

test('finance admin = admin of at least one category of the club', () => {
  assert.equal(
    isClubFinanceAdmin([
      { ...MASTER, role: 'admin' },
      { ...FEM, role: 'user' },
    ]),
    true
  );
  assert.equal(
    isClubFinanceAdmin([
      { ...FEM, role: 'user' },
      { ...MAS, role: 'coach' },
    ]),
    false
  );
  assert.equal(isClubFinanceAdmin([]), false);
  assert.equal(isClubFinanceAdmin(undefined), false);
});

test('categories come from all the workspaces of the account, sorted by name', () => {
  const mine = [{ ...MASTER, role: 'admin' }];
  assert.deepEqual(
    financeCategories([MASTER, FEM, MAS], mine).map((c) => c.id),
    ['ws_fem', 'ws_mas', 'ws_master']
  );
  assert.deepEqual(
    financeCategories([], mine).map((c) => c.id),
    ['ws_master']
  ); // all not loaded yet
  assert.equal(categoryName([FEM, MAS], 'ws_mas'), 'Masculino');
  assert.equal(categoryName([FEM], 'ws_gone'), '');
  assert.equal(categoryName([FEM], null), '');
});

test('filterByCategory keeps everything for "all" and filters by workspace_id or another key', () => {
  const rows = [
    { id: 1, workspace_id: 'ws_fem', group: 'ws_fem' },
    { id: 2, workspace_id: 'ws_master', group: 'ws_master' },
  ];
  assert.deepEqual(filterByCategory(rows, ALL_CATEGORIES), rows);
  assert.deepEqual(filterByCategory(rows, ''), rows);
  assert.deepEqual(
    filterByCategory(rows, 'ws_master').map((r) => r.id),
    [2]
  );
  assert.deepEqual(
    filterByCategory(rows, 'ws_fem', 'group').map((r) => r.id),
    [1]
  );
  assert.deepEqual(filterByCategory(undefined, 'ws_fem'), []);
});

test('default category of a form: the row, else the current one, else the first', () => {
  const categories = [FEM, MASTER];
  assert.equal(
    defaultCategoryId({ current: 'ws_master', selectedId: 'ws_fem', categories }),
    'ws_master'
  );
  assert.equal(
    defaultCategoryId({ current: undefined, selectedId: 'ws_fem', categories }),
    'ws_fem'
  );
  assert.equal(defaultCategoryId({ selectedId: 'ws_other_club', categories }), 'ws_fem');
  assert.equal(defaultCategoryId({ selectedId: 'ws_fem', categories: [] }), 'ws_fem');
  assert.equal(defaultCategoryId({ categories: [] }), '');
});

test('replaceSelectionFor only touches the items of the filtered category', () => {
  const current = { fem_cancha: 4, master_arb: 2 };
  const previous = { fem_cancha: 1, fem_dt: 1, master_arb: 9 };
  assert.deepEqual(replaceSelectionFor(current, previous, ['fem_cancha', 'fem_dt']), {
    master_arb: 2,
    fem_cancha: 1,
    fem_dt: 1,
  });
  assert.deepEqual(replaceSelectionFor(current, {}, ['fem_cancha']), { master_arb: 2 });
});

test('changedQuantityLines sends only what changed, active items only', () => {
  const items = [
    { id: 'a', is_active: true },
    { id: 'b', is_active: true },
    { id: 'c', is_active: true },
    { id: 'old', is_active: false },
  ];
  const saved = { a: 2, b: 1, old: 3 };
  const draft = { a: 2, c: 4, old: 5 };
  assert.deepEqual(changedQuantityLines(draft, saved, items), [
    { item_id: 'b', quantity: 0 },
    { item_id: 'c', quantity: 4 },
  ]);
  assert.deepEqual(changedQuantityLines(saved, saved, items), []);
});
