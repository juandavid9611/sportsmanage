import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  toSlides,
  matchLabel,
  matchScore,
  isVideoName,
  MAX_IMAGE_BYTES,
  MAX_VIDEO_BYTES,
  matchesWithMedia,
  galleryFileProblem,
  galleryContentType,
  newestMatchesFirst,
} from './match-gallery.js';
/* eslint-enable import/extensions */

test('the content type comes from the extension, never from file.type', () => {
  assert.equal(galleryContentType({ name: 'gol.M4V', type: 'video/x-m4v' }), 'video/mp4');
  assert.equal(galleryContentType({ name: 'IMG_1.MOV', type: '' }), 'video/quicktime');
  assert.equal(galleryContentType({ name: 'foto.jpeg', type: '' }), 'image/jpeg');
  assert.equal(galleryContentType({ name: 'acta.pdf', type: 'application/pdf' }), null);
  assert.equal(galleryContentType({ name: 'foto.heic', type: 'image/heic' }), null);
});

test('a file problem: type, size per kind, or none', () => {
  assert.equal(galleryFileProblem({ name: 'a.pdf', size: 10 }), 'type');
  assert.equal(galleryFileProblem({ name: 'a.jpg', size: 0 }), 'size');
  assert.equal(galleryFileProblem({ name: 'a.jpg', size: MAX_IMAGE_BYTES + 1 }), 'size');
  assert.equal(galleryFileProblem({ name: 'a.mp4', size: MAX_IMAGE_BYTES + 1 }), null);
  assert.equal(galleryFileProblem({ name: 'a.mp4', size: MAX_VIDEO_BYTES + 1 }), 'size');
  assert.equal(isVideoName('a.webm') && !isVideoName('a.png'), true);
});

test('matches newest first, and only the ones with media for the gallery', () => {
  const events = [
    { id: 'old', category: 'match', start_at: '2026-01-01T15:00:00+00:00', media: [{ key: 'k' }] },
    {
      id: 'training',
      category: 'training',
      start_at: '2026-12-01T15:00:00+00:00',
      media: [{ key: 'k' }],
    },
    { id: 'new', category: 'match', start_at: '2026-11-01T15:00:00+00:00', media: [{ key: 'k' }] },
    { id: 'empty', category: 'match', start_at: '2026-12-01T15:00:00+00:00' },
  ];
  assert.deepEqual(
    newestMatchesFirst(events).map((e) => e.id),
    ['empty', 'new', 'old']
  );
  assert.deepEqual(
    matchesWithMedia(events).map((e) => e.id),
    ['new', 'old']
  );
});

test('a match label and score', () => {
  assert.equal(matchLabel({ opponent: ' Rojos ', title: 'Liga' }), 'vs Rojos');
  assert.equal(matchLabel({ title: 'Amistoso' }), 'Amistoso');
  assert.equal(matchScore({ scores: { home: 2, away: 0 } }), '2 - 0');
  assert.equal(matchScore({ scores: null }), '');
});

test('slides: photos by src, videos as video slides (mov announced as mp4)', () => {
  assert.deepEqual(
    toSlides([
      { key: 'a/1-foto.jpg', url: 'https://x/1-foto.jpg', kind: 'image' },
      { key: 'a/2-gol.mov', url: 'https://x/2-gol.mov', kind: 'video' },
      { key: 'a/3-gol.webm', url: 'https://x/3-gol.webm', kind: 'video' },
    ]),
    [
      { src: 'https://x/1-foto.jpg' },
      { type: 'video', sources: [{ src: 'https://x/2-gol.mov', type: 'video/mp4' }] },
      { type: 'video', sources: [{ src: 'https://x/3-gol.webm', type: 'video/webm' }] },
    ]
  );
});
