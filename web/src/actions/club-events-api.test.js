import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { MAX_PAGES, uploadContentType, createClubEventsApi } from './club-events-api.js';
import {
  listKey,
  toGoing,
  toMoveBody,
  toParticipationPatch,
  shouldRetryEventsError,
  competitionRemovalMessageKey,
} from '../utils/club-event-view.js';
/* eslint-enable import/extensions */

// A fake axios: records every call and answers from `respond(method, url, body)`.
function fakeHttp(respond = () => ({})) {
  const calls = [];
  const call = (method) => async (url, body) => {
    calls.push({ method, url, body });
    const data = await respond(method, url, body);
    return { data };
  };
  return {
    calls,
    http: {
      get: call('get'),
      post: call('post'),
      put: call('put'),
      patch: call('patch'),
      delete: call('delete'),
    },
  };
}

function apiWith(respond) {
  const { calls, http } = fakeHttp(respond);
  const counters = { revalidate: 0, patchLists: [], setItem: [] };
  const api = createClubEventsApi({
    http,
    revalidate: async () => {
      counters.revalidate += 1;
    },
    patchLists: (updater) => counters.patchLists.push(updater),
    setItem: (id, data) => counters.setItem.push([id, data]),
  });
  return { api, calls, counters };
}

test('list query: workspace, then the filters that have a value, encoded', () => {
  assert.equal(
    listKey('/events', {
      workspaceId: 'ws 1',
      type: 'match',
      since: '2026-01-01T05:00:00.000Z',
      until: '2026-12-31T05:00:00.000Z',
      competitionId: 'c1',
      limit: 200,
    }),
    '/events?workspace_id=ws%201&type=match&since=2026-01-01T05%3A00%3A00.000Z' +
      '&until=2026-12-31T05%3A00%3A00.000Z&competition_id=c1&limit=200&include=participations'
  );
  assert.equal(listKey('/events', { workspaceId: null, type: 'match' }), null);
});

test('the list follows next_cursor until it ends', async () => {
  const pages = { '': ['a', 'b'], p2: ['c'], p3: ['d'] };
  const next = { '': 'p2', p2: 'p3', p3: null };
  const { api, calls } = apiWith((method, url) => {
    const cursor = decodeURIComponent((url.match(/cursor=([^&]+)/) || [])[1] || '');
    return { items: pages[cursor].map((id) => ({ id })), next_cursor: next[cursor] };
  });
  const items = await api.fetchAllPages('/events?workspace_id=ws1&limit=200');
  assert.deepEqual(
    items.map((e) => e.id),
    ['a', 'b', 'c', 'd']
  );
  assert.deepEqual(
    calls.map((c) => c.url),
    [
      '/events?workspace_id=ws1&limit=200',
      '/events?workspace_id=ws1&limit=200&cursor=p2',
      '/events?workspace_id=ws1&limit=200&cursor=p3',
    ]
  );
});

test(`the list stops after ${MAX_PAGES} pages with a permanent error`, async () => {
  const { api, calls } = apiWith(() => ({ items: [{ id: 'x' }], next_cursor: 'again' }));
  await assert.rejects(api.fetchAllPages('/events?workspace_id=ws1'), (error) => {
    assert.equal(error.permanent, true);
    assert.equal(shouldRetryEventsError(error), false);
    return true;
  });
  assert.equal(calls.length, MAX_PAGES);
});

test('a 403 (not a member of the workspace) is thrown as is and never retried', async () => {
  const forbidden = Object.assign(new Error('Forbidden'), { status: 403 });
  const { api } = apiWith(() => {
    throw forbidden;
  });
  await assert.rejects(api.fetchAllPages('/events?workspace_id=ws1'), (error) => {
    assert.equal(error.status, 403);
    assert.equal(shouldRetryEventsError(error), false);
    return true;
  });
});

test('create: notify and competition_only options', async () => {
  const { api, calls, counters } = apiWith(() => ({ id: 'e1' }));
  await api.createClubEvent({ title: 'x' }, 'ws1');
  await api.createClubEvent({ title: 'x' }, 'ws1', { notify: false });
  await api.createClubEvent({ title: 'x', competition_id: 'c1' }, 'ws1', { competitionOnly: true });
  assert.deepEqual(
    calls.map((c) => [c.method, c.url]),
    [
      ['post', '/events?workspace_id=ws1&include=participations'],
      ['post', '/events?workspace_id=ws1&notify=false&include=participations'],
      ['post', '/events?workspace_id=ws1&competition_only=true&include=participations'],
    ]
  );
  assert.equal(counters.revalidate, 3);
});

test('a competition match is created off the calendar, all day, with its competition', async () => {
  const { api, calls } = apiWith(() => ({ id: 'e1' }));
  await api.createCompetitionMatch(
    { competitionId: 'c1', date: '2026-03-01', rival: ' Rojos ' },
    'ws1'
  );
  assert.equal(calls[0].url, '/events?workspace_id=ws1&competition_only=true&include=participations');
  assert.deepEqual(calls[0].body, {
    category: 'match',
    title: 'Rojos',
    opponent: 'Rojos',
    start_at: '2026-03-01',
    all_day: true,
    competition_id: 'c1',
  });
});

test('remove from competition: one DELETE, the server outcome decides the toast', async () => {
  await Promise.all(
    ['removed_from_competition', 'deleted'].map(async (outcome) => {
      const { api, calls, counters } = apiWith(() => ({ event_id: 'e1', outcome }));
      const res = await api.removeFromCompetition({ id: 'e1', lineup: { entries: [] } }, 'ws1');
      assert.deepEqual(
        calls.map((c) => [c.method, c.url]),
        [['delete', '/events/e1/competition?workspace_id=ws1']]
      );
      assert.equal(res.outcome, outcome);
      assert.equal(counters.revalidate, 1);
    })
  );
  assert.equal(competitionRemovalMessageKey('deleted'), 'label_match_deleted');
  assert.equal(
    competitionRemovalMessageKey('removed_from_competition'),
    'label_match_removed_from_competition'
  );
});

test('drag into the all-day row sends end_at "" (the API removes the end)', () => {
  assert.deepEqual(toMoveBody({ allDay: true, start: '2026-03-01', end: '' }), {
    all_day: true,
    start_at: '2026-03-01',
    end_at: '',
  });
  assert.deepEqual(toMoveBody({ allDay: false, start: 'a', end: 'b' }), {
    all_day: false,
    start_at: 'a',
    end_at: 'b',
  });
});

test('a drag is a PUT of the move body', async () => {
  const { api, calls, counters } = apiWith(() => ({ id: 'e1' }));
  await api.updateClubEvent(
    'e1',
    toMoveBody({ allDay: true, start: '2026-03-01', end: null }),
    'ws1'
  );
  assert.deepEqual(calls[0], {
    method: 'put',
    url: '/events/e1?workspace_id=ws1&include=participations',
    body: { all_day: true, start_at: '2026-03-01', end_at: '' },
  });
  assert.deepEqual(counters.setItem, [['e1', { id: 'e1' }]]);
});

test('RSVP: optimistic patch, then the server copy, revalidated even on an error', async () => {
  const serverRow = { id: 'e1#u1', person_id: 'u1', user_id: 'u1', guest: false, name: 'Ana', rsvp: 'yes' };
  const { api, calls, counters } = apiWith(() => ({ id: 'e1', participations: [serverRow] }));
  await api.participateClubEvent('e1', true, 'ws1', { id: 'u1', displayName: 'Ana' });
  assert.deepEqual(calls[0], {
    method: 'post',
    url: '/events/e1/participate?workspace_id=ws1&include=participations',
    body: { value: true },
  });
  const [optimistic, server] = counters.patchLists;
  assert.deepEqual(
    toGoing(optimistic([{ id: 'e1', participations: [] }])[0].participations),
    [{ personId: 'u1', userId: 'u1', name: 'Ana' }]
  );
  assert.deepEqual(server([{ id: 'e1' }])[0].participations, [serverRow]);
  assert.deepEqual(counters.setItem, [['e1', { id: 'e1', participations: [serverRow] }]]);
  assert.equal(counters.revalidate, 1);

  const failing = apiWith(() => {
    throw new Error('503');
  });
  await assert.rejects(failing.api.participateClubEvent('e1', false, 'ws1'));
  assert.equal(failing.counters.revalidate, 1);
});

test('lineup save sends lineup_status with the people included and waits for the revalidation', async () => {
  const { api, calls, counters } = apiWith(() => ({ id: 'e1' }));
  await api.saveLineup(
    'e1',
    [{ roster_entry_id: 'r1', called_up: true, lineup_status: 'starter', minutes: '90', goals: 3 }],
    'ws1'
  );
  assert.deepEqual(calls[0], {
    method: 'put',
    url: '/events/e1/lineup?workspace_id=ws1&include=participations',
    body: {
      entries: [{ roster_entry_id: 'r1', called_up: true, lineup_status: 'starter', minutes: 90 }],
    },
  });
  assert.equal(counters.revalidate, 1);
});

test('participation patch: ONE snake_case field per call, the person id URL-encoded', async () => {
  const { api, calls, counters } = apiWith((method, url, body) => ({ person_id: 'x', ...body }));
  await api.patchParticipation('e1', 'u1', toParticipationPatch('attended', true), 'ws1');
  await api.patchParticipation('e1', 'guest#r2', toParticipationPatch('goals', 2), 'ws1');
  const res = await api.patchParticipation(
    'e1',
    'guest#r2',
    toParticipationPatch('yellowCard', true),
    'ws1'
  );
  assert.deepEqual(
    calls.map((c) => [c.method, c.url, c.body]),
    [
      ['patch', '/events/e1/participations/u1?workspace_id=ws1', { attended: true }],
      ['patch', '/events/e1/participations/guest%23r2?workspace_id=ws1', { goals: 2 }],
      ['patch', '/events/e1/participations/guest%23r2?workspace_id=ws1', { yellow_card: true }],
    ]
  );
  assert.deepEqual(res, { person_id: 'x', yellow_card: true }); // the row view as the API answers
  assert.equal(counters.revalidate, 3);
});

test('the retired routes and helpers are gone', () => {
  const { api } = apiWith(() => ({}));
  ['patchLineupEntryStat', 'setCalledUp'].forEach((name) => assert.equal(name in api, false));
});

test('image presign: the file type, else from the extension, else octet-stream', async () => {
  assert.equal(uploadContentType({ name: 'a.png', type: 'image/png' }), 'image/png');
  assert.equal(uploadContentType({ name: 'foto.JPG', type: '' }), 'image/jpeg');
  assert.equal(uploadContentType({ name: 'raro.xyz', type: '' }), 'application/octet-stream');
  const { api, calls } = apiWith(() => ({ urls: {} }));
  await api.presignClubEventImages('e1', [{ name: 'foto.jpg', type: '' }], 'ws1');
  assert.equal(calls[0].url, '/events/e1/images/presign?workspace_id=ws1');
  assert.deepEqual(calls[0].body, [{ file_name: 'foto.jpg', content_type: 'image/jpeg' }]);
});

test('the gallery of a match: presign with type and size, append keys, remove one by key', async () => {
  const { api, calls, counters } = apiWith((method, url) =>
    url.includes('/presign') ? { uploads: [{ file_name: 'gol.mov', key: 'k1', url: 'u1' }] } : { media: [] }
  );
  const uploads = await api.presignClubEventMedia(
    'e1',
    [{ file: { name: 'gol.mov', size: 1234, type: '' }, contentType: 'video/quicktime' }],
    'ws1'
  );
  assert.deepEqual(uploads, [{ file_name: 'gol.mov', key: 'k1', url: 'u1' }]);
  assert.equal(calls[0].url, '/events/e1/media/presign?workspace_id=ws1');
  assert.deepEqual(calls[0].body, [{ file_name: 'gol.mov', content_type: 'video/quicktime', size: 1234 }]);
  await api.addClubEventMedia('e1', ['k1'], 'ws1');
  assert.equal(calls[1].url, '/events/e1/media?workspace_id=ws1');
  assert.deepEqual(calls[1].body, { keys: ['k1'] });
  await api.removeClubEventMedia('e1', 'dev/accounts/a/events/e1/media/t-gol.mov', 'ws1');
  assert.equal(calls[2].method, 'delete');
  assert.equal(
    calls[2].url,
    '/events/e1/media?workspace_id=ws1&key=dev%2Faccounts%2Fa%2Fevents%2Fe1%2Fmedia%2Ft-gol.mov'
  );
  // the answered gallery goes into the cached lists at once (no re-read that could bring the old one back)
  assert.equal(counters.revalidate, 0);
  assert.equal(counters.patchLists.length, 2);
  const cached = [
    { id: 'e1', media: [{ key: 'k1' }] },
    { id: 'e2', media: [{ key: 'k2' }] },
  ];
  assert.deepEqual(counters.patchLists[1](cached), [
    { id: 'e1', media: [] },
    { id: 'e2', media: [{ key: 'k2' }] },
  ]);
});

test('the create screen makes a normal event without a notice; Torneos del Club stays competition-only', async () => {
  const { api, calls } = apiWith(() => ({ id: 'e1' }));
  await api.createStandaloneEvent({ category: 'match', title: 'x', competition_id: 'c1' }, 'ws1');
  await api.createCompetitionMatch({ competitionId: 'c1', date: '2026-03-01', rival: 'Rojos' }, 'ws1');
  assert.equal(calls[0].url, '/events?workspace_id=ws1&notify=false&include=participations');
  assert.equal(calls[0].url.includes('competition_only'), false);
  assert.equal(calls[0].body.competition_id, 'c1');
  assert.equal(calls[1].url, '/events?workspace_id=ws1&competition_only=true&include=participations');
});
