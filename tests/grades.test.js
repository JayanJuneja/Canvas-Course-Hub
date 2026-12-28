const test = require('node:test'), assert = require('node:assert');
const G = require('../skills/course-hub/assets/grades.js');
const item = (id, score, points, extra = {}) => ({ id, score, points, counts: true, status: score === null ? 'open' : 'graded', ...extra });
const grp = (weight, items, extra = {}) => ({ weight, items, drop_lowest: 0, drop_highest: 0, never_drop: [], ...extra });
const mark = i => i.score, near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} is not ${b}`);

test('weights are shared among groups that have marks', () =>
  near(G.course({ weighted: true, groups: [grp(40, [item('a', 80, 100)]), grp(20, [item('b', 5, 10)]), grp(40, [item('c', null, 100)])] }, mark), (40 * .8 + 20 * .5) / 60 * 100));
test('without weights, every point counts the same', () =>
  near(G.course({ weighted: false, groups: [grp(0, [item('a', 8, 10)]), grp(0, [item('b', 45, 90)])] }, mark), 53));
test('nothing marked gives null', () => assert.strictEqual(G.course({ weighted: true, groups: [grp(100, [item('a', null, 10)])] }, mark), null));
test('excused and uncounted items are ignored', () =>
  near(G.course({ weighted: false, groups: [grp(0, [item('a', 8, 10), item('b', 0, 10, { status: 'excused' }), item('c', 0, 50, { counts: false })])] }, mark), 80));
test('a lone item is never dropped', () => near(G.course({ weighted: false, groups: [grp(0, [item('a', 5, 10)], { drop_lowest: 2 })] }, mark), 50));
test('never_drop protects an item', () =>
  near(G.course({ weighted: false, groups: [grp(0, [item('a', 0, 10), item('b', 5, 10), item('c', 10, 10)], { drop_lowest: 1, never_drop: ['a'] })] }, mark), 50));

test('dropping matches a brute-force search', () => {
  let seed = 7; const rnd = n => (seed = seed * 48271 % 2147483647) % n;
  const ratio = l => l.reduce((a, i) => a + i.score, 0) / l.reduce((a, i) => a + i.points, 0);
  const choose = (l, n) => n === 0 ? [[]] : l.length < n ? [] : [...choose(l.slice(1), n - 1).map(x => [l[0], ...x]), ...choose(l.slice(1), n)];
  for (let t = 0; t < 400; t++) {
    const l = Array.from({ length: 3 + rnd(5) }, (_, k) => { const points = 1 + rnd(100); return { score: rnd(points + 1), points, never: rnd(6) === 0 }; });
    const d = 1 + rnd(l.length - 1), stay = l.filter(i => i.never), n = Math.max(l.length - d, stay.length);
    const all = choose(l.filter(i => !i.never), n - stay.length).map(x => ratio([...stay, ...x]));
    near(ratio(G.group(l, d)), Math.max(...all)); near(ratio(G.group(l, 0, d)), Math.min(...all));
  }
});
test('need() finds the average that lands on the goal', () => {
  const c = { weighted: true, groups: [grp(50, [item('a', 70, 100)]), grp(50, [])] };
  near(G.need(c, mark, 80).average.toFixed(6) * 1, 90);
  assert.ok(G.need(c, mark, 30).secured); assert.strictEqual(G.need(c, mark, 90).most, 85);
});
