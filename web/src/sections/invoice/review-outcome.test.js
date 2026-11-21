import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  REVIEW_OUTCOME,
  isReviewSettled,
  getReviewMessageKey,
  classifyReviewOutcome,
} from './review-outcome.js';
/* eslint-enable import/extensions */

test('a first decision is ok', () => {
  assert.equal(classifyReviewOutcome({ result: { replayed: false } }), REVIEW_OUTCOME.OK);
  assert.equal(classifyReviewOutcome({ result: {} }), REVIEW_OUTCOME.OK);
  assert.equal(classifyReviewOutcome({ result: undefined }), REVIEW_OUTCOME.OK);
});

test('replayed: true is a replay, never ok', () => {
  assert.equal(classifyReviewOutcome({ result: { replayed: true } }), REVIEW_OUTCOME.REPLAYED);
});

test('409 is a conflict; other errors are errors', () => {
  assert.equal(classifyReviewOutcome({ error: { status: 409 } }), REVIEW_OUTCOME.CONFLICT);
  assert.equal(classifyReviewOutcome({ error: { status: 403 } }), REVIEW_OUTCOME.ERROR);
  assert.equal(classifyReviewOutcome({ error: new Error('network') }), REVIEW_OUTCOME.ERROR);
  assert.equal(classifyReviewOutcome(), REVIEW_OUTCOME.OK);
});

test('message keys: a replay never reuses the approved/rejected text', () => {
  assert.equal(getReviewMessageKey(REVIEW_OUTCOME.OK, true), 'label_installment_approved');
  assert.equal(getReviewMessageKey(REVIEW_OUTCOME.OK, false), 'label_installment_rejected');
  assert.equal(getReviewMessageKey(REVIEW_OUTCOME.REPLAYED, true), 'label_review_already_decided');
  assert.equal(getReviewMessageKey(REVIEW_OUTCOME.REPLAYED, false), 'label_review_already_decided');
  assert.equal(getReviewMessageKey(REVIEW_OUTCOME.CONFLICT, true), 'label_review_conflict');
  assert.equal(getReviewMessageKey(REVIEW_OUTCOME.ERROR, true), null);
});

test('only ok and replayed settle the charge', () => {
  assert.equal(isReviewSettled(REVIEW_OUTCOME.OK), true);
  assert.equal(isReviewSettled(REVIEW_OUTCOME.REPLAYED), true);
  assert.equal(isReviewSettled(REVIEW_OUTCOME.CONFLICT), false);
  assert.equal(isReviewSettled(REVIEW_OUTCOME.ERROR), false);
});
