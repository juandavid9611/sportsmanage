import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  listKey,
  toLineup,
  bogotaDate,
  toEventBody,
  eventTypeOf,
  isForbidden,
  withCalledUp,
  replaceEvent,
  formCategory,
  toLineupBody,
  toDetailsBody,
  categoryColor,
  eventListPath,
  toCalendarItem,
  calledUpChanges,
  toCalendarItems,
  toClubEventView,
  isMatchCategory,
  calledUpSyncPlan,
  toEngagementMatch,
  eventListLabelKey,
  startOfLocalDayIso,
  patchParticipation,
  toEngagementMatches,
  CLUB_EVENT_CATEGORIES,
  shouldRetryEventsError,
  MAX_CALLED_UP_SYNC_ATTEMPTS,
} from './club-event-view.js';
/* eslint-enable import/extensions */

// A real-shaped GET /events item: a match on the calendar, in a competition, with details.
const EVENT = {
  id: 'e1',
  workspace_id: 'ws1',
  type: 'match',
  category: 'match',
  title: 'vs Rojos',
  start_at: '2025-11-24T16:00:00+00:00',
  end_at: '2025-11-24T18:00:00+00:00',
  all_day: false,
  location: 'Cancha 1',
  description: 'Traer peto',
  color: '#00AB55',
  participants: { u1: 'Ana' },
  bookers: { u1: { id: 'u1', name: 'Ana', approved: true, goals: 1 } },
  scores: { home: 2, away: 1 },
  opponent: 'Rojos FC',
  competition_id: 'comp1',
  lineup: {
    entries: [
      {
        roster_entry_id: 'r1',
        called_up: true,
        status: 'titular',
        minutes: 90,
        goals: 1,
        yellow_card: true,
      },
      { roster_entry_id: 'r2', called_up: false, status: '', minutes: 0 },
    ],
    saved_at: '2025-11-24T20:00:00+00:00',
  },
  images: ['https://cdn/x.jpg'],
  services: ['Vittoria Masculino', 'match'],
  content: '',
  tags: [],
  publish: 'draft',
  staff: ['u9'],
  calendar_event_id: 'c1',
  club_match_id: 'm1',
  has_details: true,
  created_at: '2025-11-01T00:00:00+00:00',
};
const COLORS = { match: '#match', training: '#training', friendly: '#friendly', other: '#other' };

test('the four categories and the type each gives', () => {
  assert.deepEqual(CLUB_EVENT_CATEGORIES, ['match', 'training', 'friendly', 'other']);
  assert.equal(eventTypeOf('training'), 'training');
  assert.equal(eventTypeOf('match'), 'match');
  assert.equal(eventTypeOf('friendly'), 'match'); // a friendly is a match
  assert.equal(eventTypeOf('other'), 'other');
  assert.equal(eventTypeOf('money'), 'other'); // a legacy value
  assert.equal(eventTypeOf(undefined), 'other');
  assert.equal(isMatchCategory('friendly'), true);
  assert.equal(isMatchCategory('training'), false);
});

test('form category: a stored category, else the type, else other', () => {
  assert.equal(formCategory({ category: 'friendly', type: 'match' }), 'friendly');
  assert.equal(formCategory({ type: 'training' }), 'training');
  assert.equal(formCategory({ category: 'money', type: 'other' }), 'other');
  assert.equal(formCategory({}), 'other');
});

test('category colour: a category, then its type, then other', () => {
  assert.equal(categoryColor('friendly', COLORS), '#friendly');
  assert.equal(categoryColor('money', COLORS), '#other');
  assert.equal(categoryColor('training', null), null);
});

test('calendar item: event id, epoch ms, picked colour wins', () => {
  const item = toCalendarItem(EVENT, COLORS);
  assert.equal(item.id, 'e1');
  assert.equal(item.start, Date.parse('2025-11-24T16:00:00Z'));
  assert.equal(typeof item.start, 'number'); // next-events compares start >= Date
  assert.equal(item.end, Date.parse('2025-11-24T18:00:00Z'));
  assert.equal(item.color, '#00AB55');
  assert.equal(item.textColor, '#00AB55');
  assert.equal(item.pickedColor, '#00AB55');
  assert.equal(item.competitionId, 'comp1');
  assert.equal(item.opponent, 'Rojos FC');
  assert.equal(item.type, 'match');
  assert.deepEqual(item.participants, { u1: 'Ana' });
  assert.equal(item.group, 'ws1');
  assert.equal(item.hasDetails, true);
});

test('calendar item without a picked colour takes the category colour', () => {
  const item = toCalendarItem({ ...EVENT, color: undefined, category: 'friendly' }, COLORS);
  assert.equal(item.color, '#friendly');
  assert.equal(item.pickedColor, '');
  const legacy = toCalendarItem({ id: 'x', type: 'other', start_at: EVENT.start_at }, COLORS);
  assert.equal(legacy.color, '#other');
  assert.equal(legacy.category, 'other');
});

test('absent optional fields become safe defaults', () => {
  const item = toCalendarItem({ id: 'cal_c2', calendar_event_id: 'c2', start_at: EVENT.start_at });
  assert.equal(item.title, '');
  assert.deepEqual(item.participants, {});
  assert.equal(item.description, null);
  assert.equal(item.end, null);
  assert.equal(item.competitionId, '');
  assert.deepEqual(toCalendarItem({ ...EVENT, participants: null }).participants, {});
});

test('the calendar lists only calendar events with a readable start, sorted by start', () => {
  const later = { ...EVENT, id: 'e3', start_at: '2025-12-01T16:00:00+00:00' };
  const notOnCalendar = { ...EVENT, id: 'e9', calendar_event_id: undefined };
  const noStart = { ...EVENT, id: 'e4', start_at: undefined };
  const bad = { ...EVENT, id: 'e5', start_at: 'not a date' };
  assert.deepEqual(
    toCalendarItems([later, notOnCalendar, EVENT, noStart, bad], COLORS).map((e) => e.id),
    ['e1', 'e3']
  );
  assert.deepEqual(toCalendarItems(undefined), []);
});

test('start of the local day is an ISO instant at local midnight', () => {
  const back = new Date(startOfLocalDayIso(new Date(2026, 10, 25, 15, 30)));
  assert.equal(back.getHours(), 0);
  assert.equal(back.getDate(), 25);
});

test('Bogota date of an instant', () => {
  assert.equal(bogotaDate('2025-11-24T03:00:00+00:00'), '2025-11-23'); // 22:00 the day before in Bogota
  assert.equal(bogotaDate('2025-11-24T05:00:00+00:00'), '2025-11-24'); // midnight Bogota
  assert.equal(bogotaDate(undefined), null);
});

test('list key: workspace first, empty filters left out, values encoded', () => {
  assert.equal(listKey('/events', {}), null);
  assert.equal(listKey('/events', { workspaceId: 'ws1' }), '/events?workspace_id=ws1');
  assert.equal(
    listKey('/events', {
      workspaceId: 'ws1',
      type: 'training',
      since: '2025-11-24T05:00:00.000Z',
      limit: 200,
    }),
    '/events?workspace_id=ws1&type=training&since=2025-11-24T05%3A00%3A00.000Z&limit=200'
  );
  assert.equal(
    listKey('/events', { workspaceId: 'ws1', competitionId: 'comp1' }),
    '/events?workspace_id=ws1&competition_id=comp1'
  );
});

test('details view model keeps the field names the details screens use', () => {
  const view = toClubEventView(EVENT);
  assert.equal(view.id, 'e1');
  assert.equal(view.name, 'vs Rojos');
  assert.equal(view.available.startDate, Date.parse(EVENT.start_at));
  assert.equal(view.available.endDate, Date.parse(EVENT.end_at));
  assert.deepEqual(view.staff, ['u9']);
  assert.deepEqual(view.scores, { home: 2, away: 1 });
  assert.equal(view.competitionId, 'comp1');
  assert.equal(view.lineup.entries[0].yellowCard, true);
  assert.equal(view.calendarEventId, 'c1');
  assert.equal(toClubEventView(undefined), undefined);
  const bare = toClubEventView({ id: 'x', type: 'training' });
  assert.deepEqual(bare.bookers, {});
  assert.equal(bare.scores, null);
  assert.equal(bare.publish, 'draft');
  assert.equal(bare.available.startDate, null);
  assert.equal(bare.lineup, null);
});

test('lineup: wire snake_case cards become the engagement flags; the body never carries stats', () => {
  const lineup = toLineup(EVENT.lineup);
  assert.deepEqual(lineup.entries[0], {
    roster_entry_id: 'r1',
    called_up: true,
    status: 'titular',
    minutes: 90,
    goals: 1,
    assists: 0,
    mvp: false,
    late: false,
    yellowCard: true,
    redCard: false,
  });
  assert.equal(lineup.saved_at, EVENT.lineup.saved_at);
  assert.equal(toLineup(undefined), null);
  assert.deepEqual(toLineupBody(lineup.entries), {
    entries: [
      { roster_entry_id: 'r1', called_up: true, status: 'titular', minutes: 90 },
      { roster_entry_id: 'r2', called_up: false, status: '', minutes: 0 },
    ],
  });
  assert.deepEqual(
    toLineupBody([{ roster_entry_id: 'r3', called_up: false, status: 'titular', minutes: 30 }]),
    {
      entries: [{ roster_entry_id: 'r3', called_up: false, status: '', minutes: 0 }],
    }
  );
});

test('engagement match row: the event itself, with its bookers', () => {
  const row = toEngagementMatch(EVENT);
  assert.equal(row.id, 'e1');
  assert.equal(row.tournament_id, 'comp1');
  assert.equal(row.date, '2025-11-24');
  assert.equal(row.rival, 'Rojos FC');
  assert.deepEqual(row.bookers, EVENT.bookers);
  assert.equal(toEngagementMatch({ ...EVENT, opponent: undefined }).rival, 'vs Rojos');
  const older = { ...EVENT, id: 'e0', start_at: '2025-10-01T16:00:00+00:00' };
  const undated = { ...EVENT, id: 'e8', start_at: undefined };
  assert.deepEqual(
    toEngagementMatches([older, undated, EVENT]).map((m) => m.id),
    ['e1', 'e0', 'e8']
  );
});

test('called-up changes follow the sign-ups of players with an account only', () => {
  const roster = [
    { id: 'r1', user_id: 'u1' },
    { id: 'r2', user_id: 'u2' },
    { id: 'r3', user_id: null },
  ];
  const bookers = { u1: { approved: false }, u2: { approved: true } };
  const lineup = toLineup(EVENT.lineup);
  assert.deepEqual(calledUpChanges(roster, bookers, lineup), [
    { rosterEntryId: 'r1', calledUp: false },
    { rosterEntryId: 'r2', calledUp: true },
  ]);
  assert.deepEqual(calledUpChanges(roster, {}, lineup), []);
  const entries = withCalledUp(lineup, calledUpChanges(roster, bookers, lineup));
  assert.deepEqual(
    entries.find((e) => e.roster_entry_id === 'r1'),
    {
      ...lineup.entries[0],
      called_up: false,
      status: '',
      minutes: 0,
    }
  );
  assert.equal(entries.find((e) => e.roster_entry_id === 'r2').called_up, true);
  assert.deepEqual(withCalledUp(null, [{ rosterEntryId: 'r5', calledUp: true }]), [
    { roster_entry_id: 'r5', called_up: true, status: '', minutes: 0 },
  ]);
});

test('event body: a training sends no title; a match carries competition and opponent', () => {
  const base = {
    title: 'Typed',
    start: 1764000000000,
    end: 1764007200000,
    allDay: false,
    location: 'Cancha',
    description: '',
    color: '',
    competitionId: 'comp1',
    opponent: ' Rojos ',
  };
  const training = toEventBody({ ...base, category: 'training' });
  assert.equal('title' in training, false);
  assert.equal('competition_id' in training, false);
  assert.equal('opponent' in training, false);
  assert.equal('color' in training, false); // no pick: the category colour is shown
  assert.equal(training.start_at, 1764000000000);
  assert.equal(training.all_day, false);
  const friendly = toEventBody({ ...base, category: 'friendly', color: '#fff' });
  assert.equal(friendly.title, 'Typed');
  assert.equal(friendly.competition_id, 'comp1');
  assert.equal(friendly.opponent, 'Rojos');
  assert.equal(friendly.color, '#fff');
  const other = toEventBody(
    { ...base, category: 'other' },
    { competitionId: 'comp1', opponent: 'Rojos' }
  );
  assert.equal(other.competition_id, ''); // leaving the match type removes the competition
  assert.equal(other.opponent, '');
  const unlinked = toEventBody({ ...base, category: 'match', competitionId: '', opponent: '' });
  assert.equal('competition_id' in unlinked, false);
  assert.equal('opponent' in unlinked, false);
});

test('details body: content, staff, services, tags, numeric scores', () => {
  assert.deepEqual(
    toDetailsBody({
      content: 'x',
      staff: ['u1'],
      services: ['match'],
      tags: [],
      scores: { home: '2', away: 0 },
    }),
    { content: 'x', staff: ['u1'], services: ['match'], tags: [], scores: { home: 2, away: 0 } }
  );
  assert.deepEqual(toDetailsBody({}), {});
});

test('optimistic RSVP adds and removes only the current user, by event id', () => {
  const user = { id: 'u2', displayName: 'Luis' };
  const [added] = patchParticipation([EVENT], 'e1', user, true);
  assert.deepEqual(added.participants, { u1: 'Ana', u2: 'Luis' });
  const [removed] = patchParticipation([added], 'e1', user, false);
  assert.deepEqual(removed.participants, { u1: 'Ana' });
  assert.deepEqual(patchParticipation([EVENT], 'other', user, true), [EVENT]);
  assert.equal(patchParticipation(undefined, 'e1', user, true), undefined);
  const [same] = patchParticipation([EVENT], 'e1', { id: 'u1', displayName: 'Otro' }, true);
  assert.deepEqual(same.participants, { u1: 'Ana' }); // keeps the name already there
  assert.deepEqual(EVENT.participants, { u1: 'Ana' }); // inputs are not mutated
});

test('replace an event in a cached list', () => {
  const updated = { ...EVENT, title: 'new' };
  assert.equal(replaceEvent([EVENT], updated)[0].title, 'new');
  assert.equal(replaceEvent(undefined, updated), undefined);
  assert.deepEqual(replaceEvent([EVENT], { id: 'zz' }), [EVENT]);
});

test('retry predicate and the membership 403', () => {
  [400, 403, 404, 503].forEach((status) => assert.equal(shouldRetryEventsError({ status }), false));
  assert.equal(shouldRetryEventsError({ permanent: true }), false);
  assert.equal(shouldRetryEventsError({ status: 500 }), true);
  assert.equal(shouldRetryEventsError(new Error('network')), true);
  assert.equal(isForbidden({ status: 403 }), true);
  assert.equal(isForbidden(undefined), false);
});

test('a cleared colour sends "" only when a colour was picked before', () => {
  const values = { category: 'other', title: 'x', start: 1, end: 2, color: '' };
  assert.equal(toEventBody(values, { pickedColor: '#fff' }).color, '');
  assert.equal('color' in toEventBody(values, { pickedColor: '' }), false);
  assert.equal('color' in toEventBody(values), false);
});

test('details and edit pages go back to the list of their type', () => {
  const routes = { matches: '/m', trainings: '/t', calendar: '/c' };
  assert.equal(eventListPath({ type: 'match', category: 'friendly' }, routes), '/m');
  assert.equal(eventListPath({ type: 'training' }, routes), '/t');
  assert.equal(eventListPath({ type: 'other' }, routes), '/c');
  assert.equal(eventListPath(undefined, routes), '/c');
  assert.equal(eventListLabelKey({ type: 'match' }), 'nav_matches');
  assert.equal(eventListLabelKey({ type: 'training' }), 'label_trainings');
  assert.equal(eventListLabelKey({ type: 'other' }), 'calendar');
});

test('called-up sync: a stale refetch after our own write does not write again', () => {
  const roster = [{ id: 'r1', user_id: 'u1' }];
  const bookers = { u1: { approved: true } };
  const stale = { entries: [], saved_at: '2026-01-01T00:00:00+00:00' };
  const first = calledUpSyncPlan({
    roster,
    bookers,
    savedLineup: stale,
    written: null,
    attempts: 0,
  });
  assert.deepEqual(first.changes, [{ rosterEntryId: 'r1', calledUp: true }]);
  // We wrote this; the cache still shows the stale lineup.
  const written = {
    entries: [{ roster_entry_id: 'r1', called_up: true, status: '', minutes: 0 }],
    saved_at: '2026-01-01T00:01:00+00:00',
  };
  const again = calledUpSyncPlan({ roster, bookers, savedLineup: stale, written, attempts: 1 });
  assert.deepEqual(again.changes, []);
  assert.equal(again.written, written); // kept until the cache catches up
  const caughtUp = calledUpSyncPlan({
    roster,
    bookers,
    savedLineup: written,
    written,
    attempts: 1,
  });
  assert.deepEqual(caughtUp.changes, []);
  assert.equal(caughtUp.written, null);
  // A booker change after the write applies on top of what we wrote.
  const withdrawn = calledUpSyncPlan({
    roster,
    bookers: { u1: { approved: false } },
    savedLineup: stale,
    written,
    attempts: 0,
  });
  assert.deepEqual(withdrawn.changes, [{ rosterEntryId: 'r1', calledUp: false }]);
  assert.equal(withdrawn.base, written);
});

test('called-up sync stops after the attempt cap', () => {
  const plan = calledUpSyncPlan({
    roster: [{ id: 'r1', user_id: 'u1' }],
    bookers: { u1: { approved: true } },
    savedLineup: null,
    written: null,
    attempts: MAX_CALLED_UP_SYNC_ATTEMPTS,
  });
  assert.deepEqual(plan.changes, []);
  assert.equal(plan.capped, true);
});
