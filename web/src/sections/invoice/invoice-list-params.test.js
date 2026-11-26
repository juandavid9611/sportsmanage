import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  clampPage,
  LIST_DEFAULTS,
  mergeListParams,
  isPendingReview,
  parseListParams,
  LIST_PARAM_KEYS,
  getUrlWriteDelay,
  NAME_DEBOUNCE_MS,
  countPendingReview,
  serializeListParams,
  listParamsSignature,
  getExternalListState,
  getNextPendingReviewId,
} from './invoice-list-params.js';
/* eslint-enable import/extensions */

const parse = (query) => parseListParams(new URLSearchParams(query));

test('an empty URL gives the defaults', () => {
  assert.deepEqual(parse(''), LIST_DEFAULTS);
  assert.deepEqual(parseListParams(null), LIST_DEFAULTS);
});

test('parse reads every filter', () => {
  const state = parse(
    'name=ana&status=partial&service=Entrenos,Torneo&tipo=order&start=2026-01-05&end=2026-02-10&page=3&rows=10&sort=dueDate:desc&revisar=abc-123'
  );
  assert.deepEqual(state, {
    name: 'ana',
    status: 'partial',
    service: ['Entrenos', 'Torneo'],
    category: ['order'],
    startDate: '2026-01-05',
    endDate: '2026-02-10',
    page: 2,
    rowsPerPage: 10,
    orderBy: 'dueDate',
    order: 'desc',
    reviewId: 'abc-123',
  });
});

test('invalid values are ignored and fall back to the defaults', () => {
  const state = parse(
    'status=hacked&start=2026-13-45&end=hoy&page=-2&rows=7&sort=password:desc&revisar=../../etc'
  );
  assert.deepEqual(state, LIST_DEFAULTS);
  assert.equal(parse('page=abc').page, 0);
  assert.equal(parse('page=0').page, 0);
  assert.equal(parse('sort=dueDate').orderBy, 'createDate');
  assert.equal(parse('sort=dueDate:sideways').orderBy, 'createDate');
  assert.equal(parse('start=2026-02-30').startDate, null); // not a real day
  assert.equal(parse('name=%20%20').name, '');
  assert.deepEqual(parse('service=,,a,,a').service, ['a']);
});

test('parse does not share the default service array between calls', () => {
  const first = parse('');
  first.service.push('x');
  assert.deepEqual(parse('').service, []);
});

test('serialize only writes what differs from the defaults', () => {
  assert.deepEqual(serializeListParams(LIST_DEFAULTS), {});
  assert.deepEqual(
    serializeListParams({
      ...LIST_DEFAULTS,
      name: ' ana ',
      status: 'paid',
      service: ['a', 'b'],
      startDate: '2026-01-05',
      endDate: '2026-02-10',
      page: 2,
      rowsPerPage: 25,
      orderBy: 'price',
      order: 'desc',
      reviewId: 'x1',
    }),
    {
      name: 'ana',
      status: 'paid',
      service: 'a,b',
      start: '2026-01-05',
      end: '2026-02-10',
      page: '3',
      rows: '25',
      sort: 'price:desc',
      revisar: 'x1',
    }
  );
  assert.deepEqual(serializeListParams({ ...LIST_DEFAULTS, status: 'all', page: 0 }), {});
});

test('serialize then parse returns the same state', () => {
  const state = {
    name: 'ana lópez',
    status: 'approval_pending',
    service: ['Entrenos'],
    category: ['order', 'Torneos'],
    startDate: '2026-03-01',
    endDate: '2026-03-31',
    page: 4,
    rowsPerPage: 10,
    orderBy: 'concept',
    order: 'asc',
    reviewId: 'abc',
  };
  assert.deepEqual(parse(new URLSearchParams(serializeListParams(state)).toString()), state);
});

test('mergeListParams replaces the list keys and keeps foreign ones', () => {
  const current = new URLSearchParams('foo=bar&status=paid&page=4&revisar=old');
  const next = mergeListParams(current, { ...LIST_DEFAULTS, name: 'ana' });
  assert.equal(next.get('foo'), 'bar');
  assert.equal(next.get('name'), 'ana');
  assert.equal(next.get('status'), null);
  assert.equal(next.get('page'), null);
  assert.equal(next.get('revisar'), null);
  assert.equal(current.get('status'), 'paid'); // input is not mutated
  assert.ok(LIST_PARAM_KEYS.includes('revisar'));
});

test('clampPage keeps the requested page inside the existing pages', () => {
  assert.equal(clampPage(2, 30, 10), 2);
  assert.equal(clampPage(5, 30, 10), 2);
  assert.equal(clampPage(5, 0, 10), 0); // list still loading
  assert.equal(clampPage(-1, 30, 10), 0);
  assert.equal(clampPage(0, 11, 10), 0);
  assert.equal(clampPage(1, 11, 10), 1);
});

test('pending review rows are the approval_pending ones', () => {
  assert.equal(isPendingReview({ status: 'approval_pending' }), true);
  assert.equal(isPendingReview({ status: 'partial' }), false);
  assert.equal(isPendingReview(undefined), false);
  assert.equal(
    countPendingReview([
      { status: 'approval_pending' },
      { status: 'paid' },
      { status: 'approval_pending' },
    ]),
    2
  );
  assert.equal(countPendingReview(undefined), 0);
});

test('getNextPendingReviewId walks the current list order', () => {
  const rows = [
    { id: 'a', status: 'paid' },
    { id: 'b', status: 'approval_pending' },
    { id: 'c', status: 'pending' },
    { id: 'd', status: 'approval_pending' },
    { id: 'e', status: 'approval_pending' },
  ];
  assert.equal(getNextPendingReviewId(rows, 'a'), 'b');
  assert.equal(getNextPendingReviewId(rows, 'b'), 'd');
  assert.equal(getNextPendingReviewId(rows, 'c'), 'd');
  assert.equal(getNextPendingReviewId(rows, 'd'), 'e');
});

test('getNextPendingReviewId wraps around and never returns the current one', () => {
  const rows = [
    { id: 'a', status: 'approval_pending' },
    { id: 'b', status: 'paid' },
    { id: 'c', status: 'approval_pending' },
  ];
  assert.equal(getNextPendingReviewId(rows, 'c'), 'a');
  assert.equal(getNextPendingReviewId([{ id: 'a', status: 'approval_pending' }], 'a'), null);
});

test('getNextPendingReviewId returns null when nothing is left to review', () => {
  assert.equal(getNextPendingReviewId([], 'a'), null);
  assert.equal(getNextPendingReviewId(undefined, 'a'), null);
  assert.equal(
    getNextPendingReviewId(
      [
        { id: 'a', status: 'paid' },
        { id: 'b', status: 'partial' },
      ],
      'a'
    ),
    null
  );
});

test('getNextPendingReviewId starts from the beginning when the current row is not in the list', () => {
  const rows = [
    { id: 'a', status: 'paid' },
    { id: 'c', status: 'approval_pending' },
    { id: 'd', status: 'approval_pending' },
  ];
  assert.equal(getNextPendingReviewId(rows, 'gone'), 'c');
  assert.equal(getNextPendingReviewId(rows, null), 'c');
});

// ----------------------------------------------------------------------
// Sincronía con la URL

const params = (query) => new URLSearchParams(query);

test('signature ignores foreign params and invalid values', () => {
  const clean = listParamsSignature(parse('status=paid'));
  assert.equal(listParamsSignature(parse('status=paid&utm=1')), clean);
  assert.equal(listParamsSignature(parse('status=paid&page=zzz&rows=7')), clean);
  assert.notEqual(listParamsSignature(parse('status=pending')), clean);
});

test('a URL equal to the last synced state is not external', () => {
  const last = listParamsSignature(parse('status=paid&page=2'));
  assert.equal(getExternalListState(params('status=paid&page=2'), last), null);
  assert.equal(getExternalListState(params('page=2&status=paid&other=x'), last), null);
});

test('a clean URL (menu click) after filters is external and gives the defaults', () => {
  const last = listParamsSignature(parse('status=paid&name=ana&revisar=abc'));
  const external = getExternalListState(params(''), last);
  assert.deepEqual(external.state, LIST_DEFAULTS);
  assert.equal(external.signature, listParamsSignature(LIST_DEFAULTS));
  // applying it once settles: no second external change, so no loop
  assert.equal(getExternalListState(params(''), external.signature), null);
});

test('back/forward to another filter set is external and parsed', () => {
  const last = listParamsSignature(parse('status=paid'));
  const external = getExternalListState(params('status=overdue&page=3&revisar=x1'), last);
  assert.equal(external.state.status, 'overdue');
  assert.equal(external.state.page, 2);
  assert.equal(external.state.reviewId, 'x1');
  assert.equal(
    getExternalListState(params('status=overdue&page=3&revisar=x1'), external.signature),
    null
  );
});

test('write delay: only the search box waits', () => {
  const state = { ...LIST_DEFAULTS, status: 'paid' };
  // URL already equal: nothing to write
  assert.equal(getUrlWriteDelay(params('status=paid'), state), 0);
  // only the name differs: debounce
  assert.equal(getUrlWriteDelay(params('status=paid'), { ...state, name: 'an' }), NAME_DEBOUNCE_MS);
  assert.equal(
    getUrlWriteDelay(params('name=an&status=paid'), { ...state, name: 'ana' }),
    NAME_DEBOUNCE_MS
  );
  // another param changed (with or without the name): immediate
  assert.equal(getUrlWriteDelay(params('status=paid'), { ...state, status: 'pending' }), 0);
  assert.equal(
    getUrlWriteDelay(params('status=paid'), { ...state, status: 'pending', name: 'an' }),
    0
  );
  assert.equal(getUrlWriteDelay(params('status=paid'), { ...state, page: 1 }), 0);
});

test('payment type filter: URL param, options from the loaded charges and matching', async () => {
  // eslint-disable-next-line import/extensions
  const mod = await import('./invoice-list-params.js');
  const parsed = mod.parseListParams(new URLSearchParams('tipo=order,Entrenos,order'));
  assert.deepEqual(parsed.category, ['order', 'Entrenos']);
  assert.equal(
    mod.serializeListParams({ ...mod.LIST_DEFAULTS, category: ['order'] }).tipo,
    'order'
  );
  assert.equal(mod.serializeListParams(mod.LIST_DEFAULTS).tipo, undefined);

  const invoices = [
    { category: 'Entrenos' },
    { category: 'Entrenos' },
    { category: 'order' },
    { category: 'Torneos' },
    { category: '' },
    {},
  ];
  assert.deepEqual(
    mod.paymentTypeOptions(invoices).map((o) => [o.value, o.count]),
    [
      ['order', 1],
      ['Entrenos', 2],
      ['Torneos', 1],
    ]
  );
  assert.equal(mod.paymentTypeLabelKey('order'), 'label_payment_type_shop');
  assert.equal(mod.paymentTypeLabelKey('Otra cosa'), null);
  assert.equal(mod.matchesPaymentType({ category: 'order' }, ['order']), true);
  assert.equal(mod.matchesPaymentType({ category: 'Entrenos' }, ['order']), false);
  assert.equal(mod.matchesPaymentType({ category: 'Entrenos' }, []), true);
});
