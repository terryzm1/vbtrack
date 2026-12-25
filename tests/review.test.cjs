const {test} = require('node:test');
const assert = require('node:assert/strict');
const review = require('../ui/static/review.js');

test('gap review uses the union of selected clips and updates after restoring a range', () => {
  const clips = [{start_frame:10, end_frame:40, selected:true}, {start_frame:30, end_frame:50, selected:true},
    {start_frame:60, end_frame:70, selected:false}, {start_frame:85, end_frame:100, selected:true}];
  const cues = [{start_frame:65, end_frame:72, reason:'near_threshold'}, {start_frame:88, end_frame:90, reason:'activity'}];
  const gaps = review.removedGaps(clips, 100, cues, 10);
  assert.deepEqual(gaps.map(gap => [gap.start_frame, gap.end_frame]), [[0,10], [50,85]]);
  assert.deepEqual(gaps[1].reasons, ['near_threshold']);
  assert.equal(gaps[1].jump_frame, 55);
  clips.push({start_frame:64, end_frame:74, selected:true});
  const updated = review.removedGaps(clips, 100, cues, 10);
  assert.deepEqual(updated.map(gap => [gap.start_frame, gap.end_frame]), [[0,10], [50,64], [74,85]]);
  assert.ok(updated.every(gap => !gap.reasons.length));
  assert.equal(review.removedGaps([], 100, [], 10)[0].end_frame, 100);
});

test('navigation cycles through unresolved flags without treating reviewed flags as pending', () => {
  const clips = [{id:1, review_flags:[]}, {id:2, review_flags:[{}], reviewed:false},
    {id:3, review_flags:[{}], reviewed:true}, {id:4, review_flags:[{}], reviewed:false}];
  assert.equal(review.nextClipId(clips, 1, 1, true), 2);
  assert.equal(review.nextClipId(clips, 2, 1, true), 4);
  assert.equal(review.nextClipId(clips, 2, -1, true), 4);
  assert.equal(review.nextClipId(clips, 4, 1), 1);
  assert.equal(review.nextClipId([], null, 1, true), null);
  assert.equal(review.nextClipId([clips[0], clips[2]], 1, 1, true), null);
});
test('in/out changes preserve original evidence and reopen review', () => {
  const original = {id:1, start_frame:10, end_frame:50, reviewed:true, review_flags:[{code:'weak_motion_start'}]};
  const edited = review.setBoundary(original, 'end', 39, 100);
  assert.equal(edited.end_frame, 40);
  assert.equal(edited.reviewed, false);
  assert.equal(edited.needs_review, true);
  assert.deepEqual(edited.review_flags, original.review_flags);
  assert.equal(original.end_frame, 50);
  assert.equal(review.setBoundary(original, 'start', 12, 100).start_frame, 12);
  assert.throws(() => review.setBoundary(original, 'start', 50, 100));
  assert.throws(() => review.setBoundary(original, 'end', 9, 100));
  assert.throws(() => review.setBoundary(original, 'end', 100, 100));
});
test('shortcuts resolve frame stepping, flag navigation, review, and save modifiers', () => {
  const key = (key, extra={}) => review.shortcut({key, ...extra});
  assert.equal(key('ArrowRight'), 'forward-frame');
  assert.equal(key('ArrowLeft', {shiftKey:true}), 'back-ten');
  assert.equal(key('N', {shiftKey:true}), 'next-flag');
  assert.equal(key('p'), 'previous-clip');
  assert.equal(key('i'), 'set-in'); assert.equal(key('o'), 'set-out');
  assert.equal(key('r'), 'reviewed'); assert.equal(key('x'), 'keep');
  assert.equal(key('s', {metaKey:true}), 'save');
  assert.equal(key('s', {ctrlKey:true}), 'save');
  assert.equal(key('r', {metaKey:true}), null);
  assert.equal(key('ArrowLeft', {altKey:true}), null);
  assert.equal(key('r', {repeat:true}), null);
  assert.equal(key('ArrowRight', {repeat:true}), 'forward-frame');
});
