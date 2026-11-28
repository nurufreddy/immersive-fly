import { describe, expect, it } from "vitest";
import { edgeFade, headingTicks, pitchRungs, ROLL_MARKS, tapeTicks } from "../src/scales";

describe("tapeTicks", () => {
  it("marks every unit and labels every fifth, from the minimum up", () => {
    const ticks = tapeTicks(4, 10, 1, 5, 0);
    expect(ticks[0]?.value).toBe(0);
    expect(ticks.at(-1)?.value).toBe(14);
    expect(ticks.filter((t) => t.major).map((t) => t.label)).toEqual(["0", "5", "10"]);
    expect(ticks.find((t) => t.value === 10)?.offset).toBe(6);
  });

  it("shows negative altitudes", () => {
    const labels = tapeTicks(-2, 20, 1, 5)
      .filter((t) => t.label !== null)
      .map((t) => t.label);
    expect(labels).toEqual(["-20", "-15", "-10", "-5", "0", "5", "10", "15"]);
  });

  it("has no rounding noise with decimal steps", () => {
    const ticks = tapeTicks(0.33, 0.5, 0.1, 5);
    expect(ticks.map((t) => t.value)).toEqual([-0.1, 0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]);
    expect(ticks.filter((t) => t.major).map((t) => t.label)).toEqual(["0.0", "0.5"]);
  });
});

describe("headingTicks", () => {
  it("labels every 10 degrees, with letters for north, east, south and west", () => {
    const labels = Object.fromEntries(
      headingTicks(3, 30)
        .filter((t) => t.label !== null)
        .map((t) => [t.label, t.offset]),
    );
    expect(labels).toEqual({ "340": -23, "350": -13, N: -3, "10": 7, "20": 17, "30": 27 });
  });

  it("wraps past 360", () => {
    const ticks = headingTicks(359, 15);
    expect(ticks.find((t) => t.label === "N")?.offset).toBe(1);
    expect(ticks.find((t) => t.label === "10")?.offset).toBe(11);
    expect(ticks.every((t) => t.value >= 0 && t.value < 360)).toBe(true);
  });

  it("puts E, S and W in their places", () => {
    expect(headingTicks(90, 5).find((t) => t.offset === 0)?.label).toBe("E");
    expect(headingTicks(180, 5).find((t) => t.offset === 0)?.label).toBe("S");
    expect(headingTicks(270, 5).find((t) => t.offset === 0)?.label).toBe("W");
  });
});

describe("pitchRungs", () => {
  it("shows rungs around the current pitch, without the horizon", () => {
    const rungs = pitchRungs(-10.5, 18);
    const values = rungs.map((r) => r.value);
    expect(values).toEqual([-25, -20, -15, -10, -5, 5]);
    expect(rungs.find((r) => r.value === -10)).toMatchObject({ major: true, label: "10" });
    expect(rungs.find((r) => r.value === -5)?.label).toBeNull();
  });

  it("stops at 90 degrees", () => {
    expect(Math.max(...pitchRungs(85, 20).map((r) => r.value))).toBe(90);
    expect(Math.min(...pitchRungs(-85, 20).map((r) => r.value))).toBe(-90);
  });
});

describe("edgeFade", () => {
  it("is 0 inside, 1 at the edge, and grows in between", () => {
    expect(edgeFade(0, 10)).toBe(0);
    expect(edgeFade(6.8, 10)).toBe(0);
    expect(edgeFade(10, 10)).toBe(1);
    expect(edgeFade(-12, 10)).toBe(1);
    expect(edgeFade(8, 10)).toBeGreaterThan(0);
    expect(edgeFade(9, 10)).toBeGreaterThan(edgeFade(8, 10));
  });
});

describe("ROLL_MARKS", () => {
  it("has long marks at 0, 30 and 60 degrees each way", () => {
    expect(ROLL_MARKS.filter((m) => m.long).map((m) => m.deg)).toEqual([-60, -30, 0, 30, 60]);
    expect(ROLL_MARKS.map((m) => m.deg)).toContain(45);
  });
});
