import test from "node:test";
import assert from "node:assert/strict";
import { chooseToteLanding } from "../src/placement.js";
const tote = {
  x: -0.00969114845,
  y: 0.49843591487,
  width: 0.46,
  depth: 0.63593501032,
};
test("two recorded stacked cans land separately on A floor", () => {
  const soup = chooseToteLanding(
    tote,
    { x: 0.074, y: 0.074 },
    { x: -0.008881, y: 0.270934 },
  );
  const tomato = chooseToteLanding(
    tote,
    { x: 0.073, y: 0.073 },
    { x: -0.011461, y: 0.269104 },
    [soup],
  );
  assert.ok(
    Math.abs(soup.x - tomato.x) >= soup.halfX + tomato.halfX + 0.008 - 1e-10 ||
      Math.abs(soup.y - tomato.y) >= soup.halfY + tomato.halfY + 0.008 - 1e-10,
  );
});
test("edge landings keep the complete footprint inside tapered tote floor", () => {
  const p = chooseToteLanding(tote, { x: 0.08, y: 0.1 }, { x: 100, y: -100 });
  assert.ok(p.x + p.halfX <= tote.x + tote.width / 2 - 0.028 + 1e-10);
  assert.ok(p.y - p.halfY >= tote.y - tote.depth / 2 + 0.028 - 1e-10);
});
test("valid free positions stay at the recorded preferred XY", () => {
  const p = chooseToteLanding(tote, { x: 0.07, y: 0.07 }, { x: 0, y: 0.4 });
  assert.equal(p.x, 0);
  assert.equal(p.y, 0.4);
});
test("oversized geometry is rejected instead of clipped through a wall", () =>
  assert.throws(() =>
    chooseToteLanding(tote, { x: 1, y: 0.1 }, { x: 0, y: 0 }),
  ));
