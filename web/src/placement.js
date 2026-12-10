// Display placement only: never changes the recorded pose or simulator result.
export function chooseToteLanding(tote, size, preferred, occupied = []) {
  const halfX = size.x / 2,
    halfY = size.y / 2,
    margin = 0.028;
  const minX = tote.x - tote.width / 2 + margin + halfX,
    maxX = tote.x + tote.width / 2 - margin - halfX;
  const minY = tote.y - tote.depth / 2 + margin + halfY,
    maxY = tote.y + tote.depth / 2 - margin - halfY;
  if (minX > maxX || minY > maxY)
    throw new Error("물체가 토트 내부보다 큽니다.");
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const px = clamp(preferred.x, minX, maxX),
    py = clamp(preferred.y, minY, maxY);
  const xs = [px, minX, maxX, (minX + maxX) / 2],
    ys = [py, minY, maxY, (minY + maxY) / 2];
  const candidates = xs.flatMap((x) => ys.map((y) => ({ x, y, halfX, halfY })));
  candidates.sort(
    (a, b) =>
      (a.x - px) ** 2 + (a.y - py) ** 2 - ((b.x - px) ** 2 + (b.y - py) ** 2),
  );
  const available = candidates.find((a) =>
    occupied.every(
      (b) =>
        Math.abs(a.x - b.x) >= a.halfX + b.halfX + 0.008 ||
        Math.abs(a.y - b.y) >= a.halfY + b.halfY + 0.008,
    ),
  );
  if (!available)
    throw new Error("A 토트에 물체가 겹치지 않는 표시 위치가 없습니다.");
  return available;
}
