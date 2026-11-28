// Tick marks for the moving scales: the airspeed and altitude tapes, the heading tape and
// the pitch ladder. Each scale shows a window around the current value. Ticks are counted
// in whole steps, so labels never show rounding noise like 0.30000000000000004.

export interface Tick {
  /** The scale value at this tick, for example 20 (m/s) or 90 (degrees). */
  readonly value: number;
  /** value minus the current value: where the tick sits relative to the pointer. */
  readonly offset: number;
  readonly major: boolean;
  /** Text next to the tick, or null for none. */
  readonly label: string | null;
}

/**
 * Ticks for a tape around center, from center - halfRange to center + halfRange.
 * Every minorStep a tick, every majorEvery ticks a labeled one. Values below min are left out.
 */
export function tapeTicks(
  center: number,
  halfRange: number,
  minorStep: number,
  majorEvery: number,
  min = Number.NEGATIVE_INFINITY,
): Tick[] {
  const first = Math.ceil((center - halfRange) / minorStep);
  const last = Math.floor((center + halfRange) / minorStep);
  const decimals = decimalsOf(minorStep * majorEvery);
  const ticks: Tick[] = [];
  for (let i = first; i <= last; i++) {
    const value = round(i * minorStep, decimalsOf(minorStep));
    if (value < min) continue;
    const major = i % majorEvery === 0;
    ticks.push({
      value,
      offset: value - center,
      major,
      label: major ? value.toFixed(decimals) : null,
    });
  }
  return ticks;
}

const CARDINALS: Readonly<Record<number, string>> = { 0: "N", 90: "E", 180: "S", 270: "W" };

/**
 * Ticks for the heading tape around centerDeg, every 5 degrees. Every 10 degrees is major.
 * North, east, south and west show a letter, the other multiples of 10 their number.
 */
export function headingTicks(centerDeg: number, halfRangeDeg: number): Tick[] {
  const step = 5;
  const first = Math.ceil((centerDeg - halfRangeDeg) / step);
  const last = Math.floor((centerDeg + halfRangeDeg) / step);
  const ticks: Tick[] = [];
  for (let i = first; i <= last; i++) {
    const raw = i * step;
    const value = ((raw % 360) + 360) % 360;
    const major = value % 10 === 0;
    const label = CARDINALS[value] ?? (major ? String(value) : null);
    ticks.push({ value, offset: raw - centerDeg, major, label });
  }
  return ticks;
}

/**
 * Pitch ladder rungs within halfRangeDeg of the current pitch, every 5 degrees, without 0
 * (that is the horizon line). Every 10 degrees is major and labeled.
 */
export function pitchRungs(pitchDeg: number, halfRangeDeg: number): Tick[] {
  const step = 5;
  const first = Math.max(Math.ceil((pitchDeg - halfRangeDeg) / step), -90 / step);
  const last = Math.min(Math.floor((pitchDeg + halfRangeDeg) / step), 90 / step);
  const rungs: Tick[] = [];
  for (let i = first; i <= last; i++) {
    if (i === 0) continue;
    const value = i * step;
    const major = value % 10 === 0;
    rungs.push({
      value,
      offset: value - pitchDeg,
      major,
      label: major ? String(Math.abs(value)) : null,
    });
  }
  return rungs;
}

/** Bank angles marked on the roll scale, in degrees. Long marks at 0, 30 and 60. */
export const ROLL_MARKS: ReadonlyArray<{ readonly deg: number; readonly long: boolean }> = [
  -60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60,
].map((deg) => ({ deg, long: deg % 30 === 0 }));

/** 0 when well inside a window, falling to 1 at its edge. Used to fade scales at their ends. */
export function edgeFade(offset: number, halfRange: number, fadeStart = 0.68): number {
  const t = Math.abs(offset) / halfRange;
  if (t <= fadeStart) return 0;
  if (t >= 1) return 1;
  const s = (t - fadeStart) / (1 - fadeStart);
  return s * s * (3 - 2 * s);
}

function decimalsOf(step: number): number {
  const text = String(step);
  const dot = text.indexOf(".");
  return dot === -1 ? 0 : text.length - dot - 1;
}

function round(value: number, decimals: number): number {
  const factor = 10 ** decimals;
  return Math.round(value * factor) / factor;
}
