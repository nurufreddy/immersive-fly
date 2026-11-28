import { describe, expect, it } from "vitest";
import {
  angleDelta,
  MAX_STEP_S,
  Smoother,
  smoothDamp,
  TWO_PI,
  wrapPi,
  wrapTwoPi,
} from "../src/smoothing";

const deg = (d: number): number => (d * Math.PI) / 180;

describe("angle helpers", () => {
  it("wraps to 0 up to 2 pi", () => {
    expect(wrapTwoPi(0)).toBe(0);
    expect(wrapTwoPi(TWO_PI)).toBe(0);
    expect(wrapTwoPi(-Math.PI / 2)).toBeCloseTo((3 * Math.PI) / 2);
    expect(wrapTwoPi(7)).toBeCloseTo(7 - TWO_PI);
    // Rounding would give exactly 2 pi here without the guard.
    expect(wrapTwoPi(-1e-17)).toBe(0);
  });

  it("wraps to -pi up to pi", () => {
    expect(wrapPi(deg(270))).toBeCloseTo(deg(-90));
    expect(wrapPi(deg(-270))).toBeCloseTo(deg(90));
    expect(wrapPi(deg(10))).toBeCloseTo(deg(10));
  });

  it("finds the short way around", () => {
    expect(angleDelta(deg(350), deg(10))).toBeCloseTo(deg(20));
    expect(angleDelta(deg(10), deg(350))).toBeCloseTo(deg(-20));
    expect(angleDelta(deg(90), deg(100))).toBeCloseTo(deg(10));
  });
});

function settle(steps: number, dt: number, target: number): number {
  let value = 0;
  let velocity = 0;
  for (let i = 0; i < steps; i++) [value, velocity] = smoothDamp(value, target, velocity, 0.12, dt);
  return value;
}

describe("smoothDamp", () => {
  it("moves toward the target and never passes it", () => {
    let value = 0;
    let velocity = 0;
    let previous = 0;
    for (let i = 0; i < 120; i++) {
      [value, velocity] = smoothDamp(value, 10, velocity, 0.12, 1 / 60);
      expect(value).toBeGreaterThanOrEqual(previous);
      expect(value).toBeLessThanOrEqual(10);
      previous = value;
    }
    expect(value).toBeCloseTo(10, 2);
  });

  it("gives the same motion at 60 and 144 frames per second", () => {
    const at60 = settle(15, 1 / 60, 10); // 0.25 s
    const at144 = settle(36, 1 / 144, 10); // 0.25 s
    expect(at60).toBeGreaterThan(5);
    expect(Math.abs(at60 - at144)).toBeLessThan(0.1);
  });
});

describe("Smoother", () => {
  it("jumps to the first value, then glides", () => {
    const s = new Smoother(0.12);
    expect(s.update(5, 1 / 60)).toBe(5);
    const next = s.update(15, 1 / 60) ?? 0;
    expect(next).toBeGreaterThan(5);
    expect(next).toBeLessThan(15);
  });

  it("clears on null and jumps again after", () => {
    const s = new Smoother(0.12);
    s.update(5, 0.016);
    expect(s.update(null, 0.016)).toBeNull();
    expect(s.value).toBeNull();
    expect(s.update(42, 0.016)).toBe(42);
  });

  it("jumps after a long pause, such as a hidden tab", () => {
    const s = new Smoother(0.12);
    s.update(0, 0.016);
    expect(s.update(100, MAX_STEP_S + 0.01)).toBe(100);
  });

  it("does not move when no time passed", () => {
    const s = new Smoother(0.12);
    s.update(1, 0.016);
    expect(s.update(9, 0)).toBe(1);
  });

  it("turns through north, not the long way round", () => {
    const s = new Smoother(0.09, "twoPi");
    s.update(deg(355), 0.016);
    for (let i = 0; i < 60; i++) {
      const value = s.update(deg(5), 1 / 60) ?? 0;
      expect(value >= deg(354) || value <= deg(6)).toBe(true);
    }
    expect(s.value).toBeCloseTo(deg(5), 3);
  });

  it("keeps roll in the range -pi up to pi", () => {
    const s = new Smoother(0.06, "pi");
    s.update(deg(179), 0.016);
    for (let i = 0; i < 30; i++) {
      const value = s.update(deg(-179), 1 / 60) ?? 0;
      expect(value).toBeGreaterThanOrEqual(-Math.PI);
      expect(value).toBeLessThan(Math.PI);
    }
  });
});
