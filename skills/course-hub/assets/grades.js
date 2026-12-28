/* Grade maths, the way Canvas does it: weighted groups, extra credit, and the "drop lowest / drop highest" rules.
   An item is {score, points, never}. Shared by the app and the tests. */
const Grades = (() => {
  const sum = (l, k) => l.reduce((a, i) => a + i[k], 0);
  const ratio = l => { const p = sum(l, 'points'); return p > 0 ? sum(l, 'score') / p : 0; };

  /* Dropping the lowest percentage is not always best when items are worth different amounts.
     Keeping n items to maximise (or minimise) total score / total points is a fractional program. Dinkelbach's method:
     guess the ratio q, keep the n items with the best score - q * points, recompute q, and repeat until it settles. */
  function keep(items, n, dir) {
    const fixed = items.filter(i => i.never), free = items.filter(i => !i.never);
    n = Math.max(n - fixed.length, 0);
    if (free.length <= n) return items;
    let q = ratio(items), best = items;
    for (let round = 0; round < 50; round++) {
      const pick = [...fixed, ...free.map(i => [dir * (i.score - q * i.points), i]).sort((a, b) => b[0] - a[0]).slice(0, n).map(x => x[1])];
      const next = ratio(pick); best = pick;
      if (Math.abs(next - q) < 1e-12) break;
      q = next;
    }
    return best;
  }

  function group(items, low = 0, high = 0) {
    if (!items.length) return items;
    low = Math.min(low, items.length - 1); high = Math.min(high, items.length - 1 - low);
    let kept = low > 0 ? keep(items, items.length - low, 1) : items;
    if (high > 0) kept = keep(kept, items.length - low - high, -1);
    return kept;
  }

  /* mark(item) gives the score to use, or null when there is none. empty is the percent assumed for a weighted
     group with nothing posted in it, or null to leave that group out. Returns a percent, or null with nothing marked. */
  function course(c, mark, empty = null) {
    const rows = c.groups.map(g => {
      const items = g.items.filter(i => i.counts && i.points !== null && i.status !== 'excused')
        .map(i => ({ score: mark(i), points: i.points, never: g.never_drop.includes(i.id) })).filter(i => i.score !== null && i.score !== undefined);
      const kept = group(items, g.drop_lowest, g.drop_highest);
      return { w: g.weight, score: sum(kept, 'score'), points: sum(kept, 'points'), blank: isBlank(g) };
    });
    if (!c.weighted) { const p = sum(rows, 'points'); return p > 0 ? sum(rows, 'score') / p * 100 : null; }
    let got = 0, of = 0;
    for (const r of rows) {
      if (r.points > 0) { got += r.w * r.score / r.points; of += r.w; }
      else if (r.blank && empty !== null) { got += r.w * empty / 100; of += r.w; }
    }
    return of > 0 ? got / Math.min(of, 100) * 100 : null;
  }

  const isBlank = g => !g.items.some(i => i.counts && i.points > 0 && i.status !== 'excused');

  /* The average needed on everything still unmarked to finish with the goal. Raising that average never lowers the
     final mark, so bisection finds it even with drop rules. */
  function need(c, mark, goal) {
    const at = x => course(c, i => { const m = mark(i); return m === null || m === undefined ? i.points * x / 100 : m; }, x);
    const lo = at(0), hi = at(100);
    if (hi === null) return null;
    if (lo >= goal) return { secured: true, final: lo };
    if (hi < goal) return { most: hi };
    let a = 0, b = 100;
    for (let k = 0; k < 40; k++) { const m = (a + b) / 2; at(m) >= goal ? b = m : a = m; }
    return { average: b };
  }
  return { course, need, group, isBlank };
})();
if (typeof module !== 'undefined') module.exports = Grades;
