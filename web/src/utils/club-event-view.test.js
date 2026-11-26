import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  itemKey,
  listKey,
  toGoing,
  withRsvp,
  toLineup,
  bogotaDate,
  toEventBody,
  eventTypeOf,
  isForbidden,
  replaceEvent,
  formCategory,
  toLineupBody,
  toAttendance,
  toDetailsBody,
  categoryColor,
  eventListPath,
  toCalendarItem,
  toCalendarItems,
  toClubEventView,
  isMatchCategory,
  attendanceStatus,
  toEngagementMatch,
  eventListLabelKey,
  ATTENDANCE_STATUS,
  attendanceByPerson,
  startOfLocalDayIso,
  toEngagementMatches,
  withAttendanceField,
  toParticipationPatch,
  CLUB_EVENT_CATEGORIES,
  shouldRetryEventsError,
} from './club-event-view.js';
/* eslint-enable import/extensions */

// Real-shaped row views (core/participation.py `view`), ordered by row id as the API sends them.
const row = (fields) => ({
  roster_entry_id: null,
  name: '',
  rsvp: null,
  attended: null,
  late: false,
  called_up: false,
  lineup_status: '',
  minutes: 0,
  goals: 0,
  assists: 0,
  yellow_card: false,
  red_card: false,
  mvp: false,
  updated_at: '2025-11-24T20:00:00+00:00',
  ...fields,
  id: `e1#${fields.person_id}`,
  event_id: 'e1',
  user_id: fields.guest ? null : fields.person_id,
  guest: !!fields.guest,
});
// u1: signed up, present, called up as a starter with a goal and a yellow card.
const ANA = row({
  person_id: 'u1',
  name: 'Ana',
  rsvp: 'yes',
  attended: true,
  roster_entry_id: 'r1',
  called_up: true,
  lineup_status: 'starter',
  minutes: 90,
  goals: 1,
  yellow_card: true,
});
// u2: withdrew but keeps a record ("dio aviso" with late recorded); not in the roster.
const LUIS = row({ person_id: 'u2', name: 'Luis', rsvp: 'no', attended: false, late: true });
// u3: signed up for an event, no attendance record (a sign-up only).
const EVA = row({ person_id: 'u3', name: 'Eva', rsvp: 'yes' });
// A guest of the roster, called up as a sub with an assist.
const GUEST = row({
  person_id: 'guest#r2',
  guest: true,
  name: 'Invitado',
  roster_entry_id: 'r2',
  called_up: true,
  lineup_status: 'sub',
  minutes: 30,
  assists: 1,
});
// A rostered user who never signed up and is not called up.
const PEDRO = row({ person_id: 'u4', name: 'Pedro', roster_entry_id: 'r0' });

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
  participations: [GUEST, ANA, LUIS, EVA, PEDRO],
  participation_summary: { going: 2, attended: 2, present: 1, called_up: 2 },
  lineup_saved_at: '2025-11-24T20:00:00+00:00',
  scores: { home: 2, away: 1 },
  opponent: 'Rojos FC',
  competition_id: 'comp1',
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
  assert.deepEqual(item.going, [
    { personId: 'u1', userId: 'u1', name: 'Ana' },
    { personId: 'u3', userId: 'u3', name: 'Eva' },
  ]);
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
  assert.deepEqual(item.going, []);
  assert.equal(item.description, null);
  assert.equal(item.end, null);
  assert.equal(item.competitionId, '');
  assert.deepEqual(toCalendarItem({ ...EVENT, participations: null }).going, []);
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

test('list key: workspace first, empty filters left out, values encoded, people included', () => {
  assert.equal(listKey('/events', {}), null);
  assert.equal(
    listKey('/events', { workspaceId: 'ws1' }),
    '/events?workspace_id=ws1&include=participations'
  );
  assert.equal(
    listKey('/events', {
      workspaceId: 'ws1',
      type: 'training',
      since: '2025-11-24T05:00:00.000Z',
      limit: 200,
    }),
    '/events?workspace_id=ws1&type=training&since=2025-11-24T05%3A00%3A00.000Z&limit=200' +
      '&include=participations'
  );
  assert.equal(
    listKey('/events', { workspaceId: 'ws1', competitionId: 'comp1' }),
    '/events?workspace_id=ws1&competition_id=comp1&include=participations'
  );
});

test('item key: the event with its people', () => {
  assert.equal(itemKey('/events', 'e1'), '/events/e1?include=participations');
  // The SWR prefix checks of the revalidation still match it.
  assert.equal(itemKey('/events', 'e1').startsWith('/events/'), true);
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
  assert.equal(view.calendarEventId, 'c1');
  assert.equal(view.lineupSavedAt, EVENT.lineup_saved_at);
  assert.equal(toClubEventView(undefined), undefined);
  const bare = toClubEventView({ id: 'x', type: 'training' });
  assert.deepEqual(bare.attendance, []);
  assert.deepEqual(bare.callUps, []);
  assert.equal(bare.lineupSavedAt, null);
  assert.equal(bare.scores, null);
  assert.equal(bare.publish, 'draft');
  assert.equal(bare.available.startDate, null);
});

test('details attendance: user rows with an attendance record only, stats in the view names', () => {
  const view = toClubEventView(EVENT);
  // Row order kept; the guest, the sign-up only and the call-up only rows are not attendance records.
  assert.deepEqual(view.attendance, [
    {
      personId: 'u1',
      userId: 'u1',
      name: 'Ana',
      attended: true,
      late: false,
      goals: 1,
      assists: 0,
      yellowCard: true,
      redCard: false,
      mvp: false,
    },
    {
      personId: 'u2',
      userId: 'u2',
      name: 'Luis',
      attended: false,
      late: true,
      goals: 0,
      assists: 0,
      yellowCard: false,
      redCard: false,
      mvp: false,
    },
  ]);
  assert.deepEqual(toAttendance(undefined), []);
  // A guest never has an attendance record, even if a row says so.
  assert.deepEqual(toAttendance([{ ...GUEST, attended: true }]), []);
});

test('details call-ups: every row with a roster entry, guests with their person id', () => {
  const { callUps } = toClubEventView(EVENT);
  assert.deepEqual(
    callUps.map((e) => [e.roster_entry_id, e.personId, e.called_up, e.lineup_status]),
    [
      ['r0', 'u4', false, ''],
      ['r1', 'u1', true, 'starter'],
      ['r2', 'guest#r2', true, 'sub'],
    ]
  );
  const guest = callUps.find((e) => e.guest);
  assert.equal(guest.userId, null);
  assert.equal(guest.assists, 1);
  assert.equal(guest.minutes, 30);
});

test('going: the RSVP yes rows, in row order', () => {
  assert.deepEqual(toGoing(EVENT.participations), [
    { personId: 'u1', userId: 'u1', name: 'Ana' },
    { personId: 'u3', userId: 'u3', name: 'Eva' },
  ]);
  assert.deepEqual(toGoing(undefined), []);
});

test('lineup from rows: starter/sub codes, stats as flags, saved_at from lineup_saved_at', () => {
  const lineup = toLineup(EVENT.participations, EVENT.lineup_saved_at);
  assert.deepEqual(lineup.entries[1], {
    personId: 'u1',
    userId: 'u1',
    guest: false,
    name: 'Ana',
    roster_entry_id: 'r1',
    called_up: true,
    lineup_status: 'starter',
    minutes: 90,
    goals: 1,
    assists: 0,
    mvp: false,
    late: false,
    yellowCard: true,
    redCard: false,
  });
  assert.equal(lineup.saved_at, EVENT.lineup_saved_at);
  // Called up by the attendance rule before any save: entries, but not registered.
  const unsaved = toLineup([ANA], undefined);
  assert.equal(unsaved.entries.length, 1);
  assert.equal(unsaved.saved_at, null);
  // A save with nobody called up still registers the match.
  assert.deepEqual(toLineup([LUIS], '2025-11-24T20:00:00+00:00'), {
    entries: [],
    saved_at: '2025-11-24T20:00:00+00:00',
  });
  assert.equal(toLineup([LUIS, EVA], null), null);
  assert.equal(toLineup(undefined), null);
});

test('lineup body: lineup_status and minutes only for the called up, never stats', () => {
  const lineup = toLineup(EVENT.participations, EVENT.lineup_saved_at);
  assert.deepEqual(toLineupBody(lineup.entries), {
    entries: [
      { roster_entry_id: 'r0', called_up: false, lineup_status: '', minutes: 0 },
      { roster_entry_id: 'r1', called_up: true, lineup_status: 'starter', minutes: 90 },
      { roster_entry_id: 'r2', called_up: true, lineup_status: 'sub', minutes: 30 },
    ],
  });
  assert.deepEqual(
    toLineupBody([
      { roster_entry_id: 'r3', called_up: false, lineup_status: 'starter', minutes: 30 },
      { roster_entry_id: 'r4', called_up: true, lineup_status: 'sub', minutes: '45' },
    ]),
    {
      entries: [
        { roster_entry_id: 'r3', called_up: false, lineup_status: '', minutes: 0 },
        { roster_entry_id: 'r4', called_up: true, lineup_status: 'sub', minutes: 45 },
      ],
    }
  );
});

test('engagement match row: the event itself, with its call-up from the rows', () => {
  const match = toEngagementMatch(EVENT);
  assert.equal(match.id, 'e1');
  assert.equal(match.tournament_id, 'comp1');
  assert.equal(match.date, '2025-11-24');
  assert.equal(match.rival, 'Rojos FC');
  assert.equal(match.lineup.saved_at, EVENT.lineup_saved_at);
  assert.equal(match.lineup.entries.length, 3);
  assert.deepEqual(Object.keys(match).sort(), [
    'calendar_event_id',
    'date',
    'has_details',
    'id',
    'lineup',
    'rival',
    'tournament_id',
  ]);
  assert.equal(toEngagementMatch({ ...EVENT, participations: [] }).lineup.entries.length, 0);
  assert.equal(toEngagementMatch({ ...EVENT, opponent: undefined }).rival, 'vs Rojos');
  const older = { ...EVENT, id: 'e0', start_at: '2025-10-01T16:00:00+00:00' };
  const undated = { ...EVENT, id: 'e8', start_at: undefined };
  assert.deepEqual(
    toEngagementMatches([older, undated, EVENT]).map((m) => m.id),
    ['e1', 'e0', 'e8']
  );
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

test('optimistic RSVP answers for the current user only, by event id', () => {
  const goingNames = (event) => toGoing(event.participations).map((p) => p.name);
  // A user with a row (withdrawn earlier) answers yes again: the row is kept.
  const [back] = withRsvp([EVENT], 'e1', { id: 'u2', displayName: 'Otro' }, true);
  assert.deepEqual(goingNames(back), ['Ana', 'Luis', 'Eva']); // keeps the name already there
  // A user without a row gets one.
  const [added] = withRsvp([EVENT], 'e1', { id: 'u9', displayName: 'Nuevo' }, true);
  assert.deepEqual(goingNames(added), ['Ana', 'Eva', 'Nuevo']);
  const mine = added.participations.at(-1);
  assert.equal(mine.id, 'e1#u9');
  assert.equal(mine.attended, null); // never an attendance record of its own
  const [removed] = withRsvp([added], 'e1', { id: 'u9' }, false);
  assert.deepEqual(goingNames(removed), ['Ana', 'Eva']);
  // Withdrawing without a row changes nothing.
  assert.equal(withRsvp([EVENT], 'e1', { id: 'u9' }, false)[0], EVENT);
  assert.deepEqual(withRsvp([EVENT], 'other', { id: 'u9' }, true), [EVENT]);
  assert.equal(withRsvp(undefined, 'e1', { id: 'u9' }, true), undefined);
  // A guest row never answers for a user.
  const [guestOnly] = withRsvp(
    [{ id: 'e1', participations: [GUEST] }],
    'e1',
    { id: 'guest#r2' },
    true
  );
  assert.equal(guestOnly.participations.length, 2);
  assert.equal(GUEST.rsvp, null); // inputs are not mutated
  assert.deepEqual(goingNames(EVENT), ['Ana', 'Eva']);
});

test('attendance grid status: no record is Ausente, attended Asistió, else Dio aviso', () => {
  const byPerson = attendanceByPerson(toClubEventView(EVENT).attendance);
  assert.equal(attendanceStatus(byPerson, 'u1'), ATTENDANCE_STATUS.ASISTIO);
  assert.equal(attendanceStatus(byPerson, 'u2'), ATTENDANCE_STATUS.AVISO);
  assert.equal(attendanceStatus(byPerson, 'u3'), ATTENDANCE_STATUS.AUSENTE); // signed up, no record
  assert.equal(attendanceStatus(byPerson, 'nobody'), ATTENDANCE_STATUS.AUSENTE);
  assert.equal(attendanceStatus(undefined, 'u1'), ATTENDANCE_STATUS.AUSENTE);
});

test('one attendance field changes on one person only, inputs not mutated', () => {
  const view = toClubEventView(EVENT);
  const next = withAttendanceField(view, 'u2', 'attended', true);
  assert.equal(
    attendanceStatus(attendanceByPerson(next.attendance), 'u2'),
    ATTENDANCE_STATUS.ASISTIO
  );
  assert.equal(next.attendance[0], view.attendance[0]);
  assert.equal(view.attendance[1].attended, false);
  assert.equal(withAttendanceField(undefined, 'u2', 'attended', true), undefined);
});

test('participation patch body: ONE snake_case field, numbers and booleans', () => {
  assert.deepEqual(toParticipationPatch('attended', false), { attended: false });
  assert.deepEqual(toParticipationPatch('goals', 3), { goals: 3 });
  assert.deepEqual(toParticipationPatch('assists', '2'), { assists: 2 });
  assert.deepEqual(toParticipationPatch('yellowCard', true), { yellow_card: true });
  assert.deepEqual(toParticipationPatch('redCard', 0), { red_card: false });
  assert.deepEqual(toParticipationPatch('mvp', 1), { mvp: true });
  assert.deepEqual(toParticipationPatch('late', true), { late: true });
  assert.throws(() => toParticipationPatch('approved', true));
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
