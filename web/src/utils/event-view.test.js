import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  toCalendarItem,
  toCalendarItems,
  startOfLocalDayIso,
  eventsReadsEnabled,
  shouldRetryEventsError,
  patchEventParticipation,
} from './event-view.js';
/* eslint-enable import/extensions */

// A real-shaped pair: the GET /calendar item and the GET /events item the mirror builds from it.
const CALENDAR_ITEM = {
  id: 'c1',
  title: 'vs Rojos',
  start: 1764000000000,
  end: 1764007200000,
  location: 'Cancha 1',
  description: 'Traer peto',
  color: '#00AB55',
  participants: { u1: 'Ana' },
  group: 'ws1',
  tourId: 't1',
  clubMatchId: 'm1',
  allDay: false,
  category: 'match',
};
const EVENT = {
  id: 't1',
  origin: 'calendar',
  type: 'match',
  category: 'match',
  title: 'vs Rojos',
  start_at: '2025-11-24T16:00:00+00:00',
  end_at: '2025-11-24T18:00:00+00:00',
  all_day: false,
  workspace_id: 'ws1',
  location: 'Cancha 1',
  description: 'Traer peto',
  color: '#00AB55',
  participants: { u1: 'Ana' },
  tour_id: 't1',
  calendar_event_id: 'c1',
  club_match_id: 'm1',
};
const NEXT_EVENTS_FIELDS = ['id', 'title', 'start', 'location', 'description', 'color', 'participants'];

test('an Event gives next-events exactly what the calendar item gives it', () => {
  const item = toCalendarItem(EVENT);
  NEXT_EVENTS_FIELDS.forEach((field) => assert.deepEqual(item[field], CALENDAR_ITEM[field], field));
  assert.equal(typeof item.start, 'number'); // next-events compares start >= Date
  assert.equal(item.textColor, '#00AB55');
});

test('absent optional fields become safe defaults', () => {
  const item = toCalendarItem({ id: 'cal_c2', calendar_event_id: 'c2', start_at: '2025-11-24T16:00:00+00:00' });
  assert.equal(item.title, '');
  assert.deepEqual(item.participants, {});
  assert.equal(item.description, null);
  assert.equal(item.end, null);
});

test('only calendar-backed events with a start are listed, sorted by start', () => {
  const later = { ...EVENT, calendar_event_id: 'c3', start_at: '2025-12-01T16:00:00+00:00' };
  const tourOnly = { ...EVENT, id: 't9', calendar_event_id: undefined };
  const noStart = { ...EVENT, calendar_event_id: 'c4', start_at: undefined };
  assert.deepEqual(
    toCalendarItems([later, tourOnly, EVENT, noStart]).map((e) => e.id),
    ['c1', 'c3']
  );
});

test('start of the local day is an ISO instant at local midnight', () => {
  const iso = startOfLocalDayIso(new Date(2026, 10, 25, 15, 30));
  const back = new Date(iso);
  assert.equal(back.getHours(), 0);
  assert.equal(back.getDate(), 25);
});

test('flag: override wins, then env, default off; anything else is ignored', () => {
  assert.equal(eventsReadsEnabled(undefined, null), false);
  assert.equal(eventsReadsEnabled('on', null), true);
  assert.equal(eventsReadsEnabled('ON ', null), true);
  assert.equal(eventsReadsEnabled('on', 'off'), false);
  assert.equal(eventsReadsEnabled('off', 'on'), true);
  assert.equal(eventsReadsEnabled('yes', 'maybe'), false);
});

test('optimistic participation patch adds and removes only the current user', () => {
  const user = { id: 'u2', displayName: 'Luis' };
  const [added] = patchEventParticipation([EVENT], 'c1', user, true);
  assert.deepEqual(added.participants, { u1: 'Ana', u2: 'Luis' });
  const [removed] = patchEventParticipation([added], 'c1', user, false);
  assert.deepEqual(removed.participants, { u1: 'Ana' });
  assert.deepEqual(patchEventParticipation([EVENT], 'other', user, true), [EVENT]);
  assert.equal(patchEventParticipation(undefined, 'c1', user, true), undefined);
  assert.deepEqual(EVENT.participants, { u1: 'Ana' }); // inputs are not mutated
});

test('patch keeps the name of a user already present', () => {
  const user = { id: 'u1', displayName: 'Otro' };
  const [same] = patchEventParticipation([EVENT], 'c1', user, true);
  assert.deepEqual(same.participants, { u1: 'Ana' });
});

test('participants null defaults to an empty map', () => {
  assert.deepEqual(toCalendarItem({ ...EVENT, participants: null }).participants, {});
});

test('an unparseable start_at is dropped from the list', () => {
  const bad = { ...EVENT, calendar_event_id: 'c5', start_at: 'not a date' };
  assert.deepEqual(toCalendarItems([bad, EVENT]).map((e) => e.id), ['c1']);
});

test('retry predicate: permanent errors are not retried', () => {
  [403, 404, 503].forEach((status) => assert.equal(shouldRetryEventsError({ status }), false));
  assert.equal(shouldRetryEventsError({ permanent: true }), false);
  assert.equal(shouldRetryEventsError({ status: 500 }), true);
  assert.equal(shouldRetryEventsError(new Error('network')), true);
});
