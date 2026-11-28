// Smooth motion between telemetry updates.
//
// The bridge sends 20 frames per second, and some values (airspeed, altitude) change only
// 10 times per second. The screen redraws 60 or more times per second, so drawing only the
// newest value would move the HUD in small steps. Instead every value glides toward the
// newest one like a critically damped spring: quick, smooth, and it stops at the target
// instead of swinging past it. The smoothing time sets how quickly it catches up.

export const TWO_PI = 2 * Math.PI;

/** Wrap an angle in radians to the range 0 up to 2 pi. */
export function wrapTwoPi(angle: number): number {
  const a = angle % TWO_PI;
  const wrapped = a < 0 ? a + TWO_PI : a;
  // Rounding can land exactly on 2 pi, for example for -1e-17.
  return wrapped >= TWO_PI ? 0 : wrapped;
}

/** Wrap an angle in radians to the range -pi up to pi. */
export function wrapPi(angle: number): number {
  return wrapTwoPi(angle + Math.PI) - Math.PI;
}

/** The shortest signed turn from one angle to another: from 350° to 10° is +20°, not -340°. */
export function angleDelta(from: number, to: number): number {
  return wrapPi(to - from);
}

/**
 * One step of a critically damped spring from current toward target.
 * Returns the new value and the new velocity. smoothTimeS is roughly the time to catch up.
 * The math is the frame rate independent approximation from Game Programming Gems 4, 1.10.
 */
export function smoothDamp(
  current: number,
  target: number,
  velocity: number,
  smoothTimeS: number,
  dtS: number,
): [value: number, velocity: number] {
  const omega = 2 / smoothTimeS;
  const x = omega * dtS;
  const decay = 1 / (1 + x + 0.48 * x * x + 0.235 * x * x * x);
  const change = current - target;
  const temp = (velocity + omega * change) * dtS;
  let nextVelocity = (velocity - omega * temp) * decay;
  let next = target + (change + temp) * decay;
  const before = target - current;
  if (before !== 0 && Math.sign(before) !== Math.sign(target - next)) {
    next = target; // it would pass the target: stop there
    nextVelocity = 0;
  }
  return [next, nextVelocity];
}

/** Longer gaps than this (a hidden browser tab, a slow frame) jump straight to the target. */
export const MAX_STEP_S = 0.25;

export type Wrap = "none" | "pi" | "twoPi";

/** Smooths one value over time. Angles take the short way around. */
export class Smoother {
  private current: number | null = null;
  private velocity = 0;

  constructor(
    private readonly smoothTimeS: number,
    private readonly wrap: Wrap = "none",
  ) {}

  /** The value to draw now, or null when unknown. */
  get value(): number | null {
    return this.current;
  }

  /** Move toward target for dtS seconds. A null target means unknown and clears the value. */
  update(target: number | null, dtS: number): number | null {
    if (target === null) {
      this.current = null;
      this.velocity = 0;
      return null;
    }
    if (this.current === null || dtS > MAX_STEP_S) {
      this.current = this.wrapped(target);
      this.velocity = 0;
      return this.current;
    }
    if (dtS <= 0) return this.current;
    const goal = this.wrap === "none" ? target : this.current + angleDelta(this.current, target);
    const [next, velocity] = smoothDamp(this.current, goal, this.velocity, this.smoothTimeS, dtS);
    this.velocity = velocity;
    this.current = this.wrapped(next);
    return this.current;
  }

  private wrapped(value: number): number {
    if (this.wrap === "pi") return wrapPi(value);
    if (this.wrap === "twoPi") return wrapTwoPi(value);
    return value;
  }
}
