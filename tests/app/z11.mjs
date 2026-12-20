// Decision Z11 (contract §9.12) for comparing a JavaScript result with a stored reference. The references were written on Windows;
// V8 on macOS rounds Math.log/exp/pow differently in the last bit, so a value of class `ulp2` may differ by 2 units in the last place and
// a value of class `rel` by |Δ| <= 1e-12 * max(1, |reference|). Class `exact` (and every `fragile` value, the missing pattern, -0) stays Object.is.

const view = new DataView(new ArrayBuffer(8));

/** Position of a finite double on the line of all doubles: neighbours differ by 1, +0 and -0 share position 0. */
function orderedBits(x) {
  view.setFloat64(0, x);
  const bits = view.getBigInt64(0);
  return bits < 0n ? -(bits & 0x7fffffffffffffffn) : bits;
}

/** Number of representable doubles between two finite numbers (BigInt). */
export function ulpDistance(a, b) {
  const d = orderedBits(a) - orderedBits(b);
  return d < 0n ? -d : d;
}

/** True when `actual` meets the reference `expected` under tolerance class `cls` ('exact' | 'ulp2' | 'rel'). Non-numbers are always exact. */
export function withinClass(actual, expected, cls) {
  if (Object.is(actual, expected)) return true;
  if (cls !== 'ulp2' && cls !== 'rel') return false;
  if (typeof actual !== 'number' || typeof expected !== 'number' || !Number.isFinite(actual) || !Number.isFinite(expected)) return false;
  if (cls === 'ulp2') return ulpDistance(actual, expected) <= 2n;
  return Math.abs(actual - expected) <= 1e-12 * Math.max(1, Math.abs(expected));
}
