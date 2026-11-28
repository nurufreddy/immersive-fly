// The layout must fit and must not overlap on common screens, from a laptop to a 4K
// monitor, an ultrawide, a portrait tablet and a phone.

import { describe, expect, it } from "vitest";
import { computeLayout, type Layout, type Rect } from "../src/layout";
import { theme } from "../src/theme";

const SIZES: Array<[number, number]> = [
  [1920, 1080],
  [1440, 900],
  [1280, 800],
  [1280, 720],
  [1024, 768],
  [1280, 1024],
  [2560, 1080],
  [3840, 2160],
  [800, 1280],
  [390, 844],
];

const EPSILON = 0.001;

function inside(r: Rect, layout: Layout): boolean {
  return (
    r.x >= -EPSILON &&
    r.y >= -EPSILON &&
    r.x + r.w <= layout.width + EPSILON &&
    r.y + r.h <= layout.height + EPSILON &&
    r.w >= 0 &&
    r.h >= 0
  );
}

function overlap(a: Rect, b: Rect): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

function union(...rects: Rect[]): Rect {
  const x = Math.min(...rects.map((r) => r.x));
  const y = Math.min(...rects.map((r) => r.y));
  const right = Math.max(...rects.map((r) => r.x + r.w));
  const bottom = Math.max(...rects.map((r) => r.y + r.h));
  return { x, y, w: right - x, h: bottom - y };
}

/** The roll scale with its marks and the zero triangle, as a box. */
function rollScaleBox(l: Layout): Rect {
  const reach = (l.rollRadius + 2.1 * l.u) * Math.sin(Math.PI / 3);
  const top = l.cy - l.rollRadius - 2.4 * l.u;
  return { x: l.cx - reach, y: top, w: 2 * reach, h: l.cy - top - l.rollRadius * 0.5 };
}

/** A readout box: the tape plus the overhang on both sides and the point toward the middle. */
function readoutBox(l: Layout, tape: Rect): Rect {
  const overhang = (theme.size.readoutOverhang + 1.1) * l.u;
  const h = theme.size.readoutHeight * l.u;
  return { x: tape.x - overhang, y: l.cy - h / 2, w: tape.w + 2 * overhang, h };
}

describe.each(SIZES)("layout at %i x %i", (width, height) => {
  const l = computeLayout(width, height);
  const leftColumn = union(l.speedCaption, l.speedTape, l.throttleBar, l.speedInfo);
  const rightColumn = union(l.altitudeCaption, l.altitudeTape, l.climbBar, l.altitudeInfo);
  const parts: Record<string, Rect> = {
    mode: l.mode,
    status: l.status,
    heading: l.heading,
    left: leftColumn,
    right: rightColumn,
    bottom: l.bottom,
  };

  it("uses 1% of the shorter side as its unit", () => {
    expect(l.u).toBeCloseTo(Math.min(width, height) / 100);
  });

  it("keeps everything on screen", () => {
    for (const [name, r] of Object.entries({ ...parts, alert: l.alert })) {
      expect(inside(r, l), name).toBe(true);
    }
    expect(inside(readoutBox(l, l.speedTape), l)).toBe(true);
    expect(inside(readoutBox(l, l.altitudeTape), l)).toBe(true);
  });

  it("does not overlap its parts", () => {
    const names = Object.keys(parts);
    for (const [i, a] of names.entries()) {
      for (const b of names.slice(i + 1)) {
        expect(overlap(parts[a] as Rect, parts[b] as Rect), `${a} and ${b}`).toBe(false);
      }
    }
  });

  it("keeps the roll scale clear of the tapes and the heading tape", () => {
    const roll = rollScaleBox(l);
    expect(overlap(roll, l.speedTape)).toBe(false);
    expect(overlap(roll, l.altitudeTape)).toBe(false);
    expect(overlap(roll, l.heading)).toBe(false);
    expect(l.ladderRadius).toBeLessThan(l.rollRadius);
  });

  it("puts the aircraft symbol level with the readouts", () => {
    expect(l.cy).toBeCloseTo(l.speedTape.y + l.speedTape.h / 2);
    expect(l.cy).toBeCloseTo(l.altitudeTape.y + l.altitudeTape.h / 2);
    expect(l.cx).toBeCloseTo(width / 2);
  });

  it("has room for the instruments", () => {
    expect(l.speedTape.h).toBeGreaterThan(30 * l.u);
    expect(l.rollRadius).toBeGreaterThan(10 * l.u);
    expect(l.ladderHalfRange).toBeGreaterThan(8);
  });
});

describe("layout rows", () => {
  it("puts the heading tape between mode and status on a wide screen", () => {
    const l = computeLayout(1440, 900);
    expect(l.heading.y).toBe(l.mode.y);
    expect(l.heading.w).toBeCloseTo(theme.size.headingWidth * l.u);
  });

  it("moves the heading tape to a second row on a narrow screen", () => {
    const l = computeLayout(800, 1280);
    expect(l.heading.y).toBeGreaterThan(l.mode.y + l.mode.h);
  });
});
