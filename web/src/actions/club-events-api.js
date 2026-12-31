// The `/events` requests, with the HTTP client and the cache revalidation injected: actions/club-events.js wires the
// real axios instance and SWR's mutate; the tests (club-events-api.test.js, `node --test`) pass fakes.
// Relative imports with the extension: `node --test` (ESM) does not resolve the `src/` alias.
/* eslint-disable import/extensions */
import { contentTypeFor } from '../utils/upload-content-type.js';
import {
  withRsvp,
  replaceEvent,
  toLineupBody,
  INCLUDE_PARTICIPATIONS,
} from '../utils/club-event-view.js';
/* eslint-enable import/extensions */

export const EVENTS_URL = '/events';
export const PAGE_SIZE = 200; // the API maximum
export const MAX_PAGES = 25;

const itemUrl = (path, workspaceId, query = {}) => {
  const params = [['workspace_id', workspaceId], ...Object.entries(query)];
  return `${EVENTS_URL}${path}?${params.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')}`;
};

// A write that answers the event view, with its people as `participations` (since the API's P2 every view carries
// them; `include` is still sent and accepted).
const viewUrl = (path, workspaceId, query = {}) =>
  itemUrl(path, workspaceId, { ...query, include: INCLUDE_PARTICIPATIONS });

// The content type of an upload: the file's own, else deduced from its extension, else a generic one.
export function uploadContentType(file) {
  try {
    return contentTypeFor(file);
  } catch (error) {
    return 'application/octet-stream';
  }
}

// http: { get, post, put, patch, delete } (axios-like, resolving to { data }).
// revalidate(): refreshes the cached /events keys (returns a promise).
// patchLists(updater) / setItem(id, data): write the cached lists / one item without a request.
export function createClubEventsApi({
  http,
  revalidate,
  patchLists = () => {},
  setItem = () => {},
}) {
  // Every page of one list (follows next_cursor). More than MAX_PAGES pages is an error, never retried; an HTTP
  // error (a 403 when the user is not a member of the workspace) is thrown as is.
  async function fetchAllPages(url) {
    const items = [];
    let cursor = null;
    for (let page = 0; page < MAX_PAGES; page += 1) {
      const pageUrl = cursor ? `${url}&cursor=${encodeURIComponent(cursor)}` : url;
      // eslint-disable-next-line no-await-in-loop
      const res = await http.get(pageUrl);
      items.push(...(res.data?.items || []));
      cursor = res.data?.next_cursor;
      if (!cursor) return items;
    }
    const tooMany = new Error('Too many event pages');
    tooMany.permanent = true;
    throw tooMany;
  }

  // options.notify (default true): send the "new event" notice to the workspace.
  // options.competitionOnly: a competition match off the calendar, without details and without a notice (the old
  // match create); the body must carry competition_id.
  async function createClubEvent(body, workspaceId, { notify, competitionOnly } = {}) {
    const query = {};
    if (competitionOnly) query.competition_only = 'true';
    else if (notify === false) query.notify = 'false';
    const res = await http.post(viewUrl('', workspaceId, query), body);
    revalidate();
    return res.data;
  }

  async function updateClubEvent(id, body, workspaceId) {
    const res = await http.put(viewUrl(`/${id}`, workspaceId), body);
    setItem(id, res.data);
    revalidate();
    return res.data;
  }

  async function deleteClubEvent(id, workspaceId) {
    const res = await http.delete(itemUrl(`/${id}`, workspaceId));
    revalidate();
    return res.data;
  }

  // RSVP of the signed-in user. `user` (optional) shows the change in the cached lists at once; then the server copy
  // replaces it, and the lists are revalidated either way (an error undoes the optimistic change).
  async function participateClubEvent(id, value, workspaceId, user) {
    if (user) patchLists((events) => withRsvp(events, id, user, value));
    try {
      const res = await http.post(viewUrl(`/${id}/participate`, workspaceId), { value });
      patchLists((events) => replaceEvent(events, res.data));
      setItem(id, res.data);
      return res.data;
    } finally {
      revalidate();
    }
  }

  // Attendance or stat fields of one person of an event (`personId`: a user id, or `guest#<roster entry id>` for a
  // guest, URL-encoded). `fields`: a partial snake_case body ({ attended }, { goals: 2 }, { yellow_card: true }, ...;
  // see toParticipationPatch). Answers the row view.
  async function patchParticipation(id, personId, fields, workspaceId) {
    const res = await http.patch(
      itemUrl(`/${id}/participations/${encodeURIComponent(personId)}`, workspaceId),
      fields
    );
    revalidate();
    return res.data;
  }

  async function presignClubEventImages(id, files, workspaceId) {
    const specs = files.map((file) => ({
      file_name: file.name,
      content_type: uploadContentType(file),
    }));
    const res = await http.post(itemUrl(`/${id}/images/presign`, workspaceId), specs);
    return res.data;
  }

  async function addClubEventImages(id, fileNames, workspaceId) {
    const res = await http.post(itemUrl(`/${id}/images`, workspaceId), fileNames);
    revalidate();
    return res.data;
  }

  // The gallery of a match (photos and videos; admin and coach). `files`: [{ file, contentType }] with the gallery
  // content type (utils/match-gallery.js). Answers [{ file_name, key, url }] in the same order.
  async function presignClubEventMedia(id, files, workspaceId) {
    const specs = files.map(({ file, contentType }) => ({
      file_name: file.name,
      content_type: contentType,
      size: file.size,
    }));
    const res = await http.post(itemUrl(`/${id}/media/presign`, workspaceId), specs);
    return res.data.uploads;
  }

  // The gallery the API answers goes straight into the cached lists: a list read right after the write can still
  // come from the index before it (seconds), and would show the old gallery. Only these two calls change `media`.
  const showMedia = (id, media) =>
    patchLists((events) =>
      Array.isArray(events) ? events.map((e) => (e.id === id ? { ...e, media } : e)) : events
    );

  // Appends the uploaded keys to the match's gallery; answers the gallery [{ key, url, kind }].
  async function addClubEventMedia(id, keys, workspaceId) {
    const res = await http.post(itemUrl(`/${id}/media`, workspaceId), { keys });
    showMedia(id, res.data.media);
    return res.data.media;
  }

  // Removes one file from the match's gallery (and from storage); answers the gallery.
  async function removeClubEventMedia(id, key, workspaceId) {
    const res = await http.delete(itemUrl(`/${id}/media`, workspaceId, { key }));
    showMedia(id, res.data.media);
    return res.data.media;
  }

  // The create screen (/dashboard/events/new): a normal event (on the calendar, with details) that notifies nobody,
  // as the old standalone create; with `competition_id` in the body it is a match of that competition.
  async function createStandaloneEvent(body, workspaceId) {
    return createClubEvent(body, workspaceId, { notify: false });
  }

  // A match of a competition, all day on `date` ("YYYY-MM-DD"), exactly like the old match create: off the
  // calendar, without details, no notice. `staff`: the coaching staff (user ids), counted in the coach's career.
  async function createCompetitionMatch({ competitionId, date, rival, staff }, workspaceId) {
    const name = rival.trim();
    return createClubEvent(
      {
        category: 'match',
        title: name,
        opponent: name,
        start_at: date,
        all_day: true,
        competition_id: competitionId,
        ...(staff?.length ? { staff } : {}),
      },
      workspaceId,
      { competitionOnly: true }
    );
  }

  // Waits for the first revalidation, so a caller that reacts to the cached lists sees the saved lineup.
  async function saveLineup(id, entries, workspaceId) {
    const res = await http.put(viewUrl(`/${id}/lineup`, workspaceId), toLineupBody(entries));
    await revalidate();
    return res.data;
  }

  // "Delete" in a competition's match list; the server decides: an event on the calendar or with details only
  // leaves its competition, a bare competition match is deleted. Returns { event_id, outcome }.
  async function removeFromCompetition(match, workspaceId) {
    const res = await http.delete(itemUrl(`/${match.id}/competition`, workspaceId));
    revalidate();
    return res.data;
  }

  return {
    fetchAllPages,
    createClubEvent,
    updateClubEvent,
    deleteClubEvent,
    participateClubEvent,
    patchParticipation,
    presignClubEventImages,
    addClubEventImages,
    presignClubEventMedia,
    addClubEventMedia,
    removeClubEventMedia,
    createStandaloneEvent,
    createCompetitionMatch,
    saveLineup,
    removeFromCompetition,
  };
}
