import { describe, expect, it } from "vitest";
import {
  duration,
  fixed,
  heading,
  landedText,
  MODE_DESCRIPTIONS,
  modeDescription,
  percent,
  readout,
  signed,
  UNKNOWN,
  vtolText,
} from "../src/format";

const rad = (d: number): number => (d * Math.PI) / 180;

describe("numbers", () => {
  it("never shows -0.0", () => {
    expect(fixed(-0.04, 1)).toBe("0.0");
    expect(fixed(-0.06, 1)).toBe("-0.1");
  });

  it("splits readouts into a large whole part and a small decimal", () => {
    expect(readout(12.44)).toEqual({ whole: "12", fraction: ".4" });
    expect(readout(-3.26)).toEqual({ whole: "-3", fraction: ".3" });
    expect(readout(-0.04)).toEqual({ whole: "0", fraction: ".0" });
    expect(readout(999.94)).toEqual({ whole: "999", fraction: ".9" });
    expect(readout(999.96)).toEqual({ whole: "1000", fraction: "" });
    expect(readout(1234.4)).toEqual({ whole: "1234", fraction: "" });
    expect(readout(null)).toEqual({ whole: UNKNOWN, fraction: "" });
  });

  it("signs climb rates", () => {
    expect(signed(0.44)).toBe("+0.4");
    expect(signed(-1.24)).toBe("-1.2");
    expect(signed(0.04)).toBe("0.0");
    expect(signed(-0.04)).toBe("0.0");
    expect(signed(null)).toBe(UNKNOWN);
  });

  it("shows headings with three digits, 360 as 000", () => {
    expect(heading(0)).toBe("000");
    expect(heading(rad(5))).toBe("005");
    expect(heading(rad(356.4))).toBe("356");
    expect(heading(rad(359.6))).toBe("000");
    expect(heading(null)).toBe(UNKNOWN);
  });

  it("shows percent and durations", () => {
    expect(percent(80)).toBe("80%");
    expect(percent(null)).toBe(UNKNOWN);
    expect(duration(0.84)).toBe("0.8 s");
    expect(duration(3.36)).toBe("3.4 s");
    expect(duration(9.96)).toBe("10 s");
    expect(duration(12.4)).toBe("12 s");
    expect(duration(125)).toBe("2 min");
  });
});

// The ArduPlane mode names in pymavlink 2.4.50 (mavutil.mode_mapping_apm).
const PYMAVLINK_PLANE_MODES = [
  "MANUAL",
  "CIRCLE",
  "STABILIZE",
  "TRAINING",
  "ACRO",
  "FBWA",
  "FBWB",
  "CRUISE",
  "AUTOTUNE",
  "AUTO",
  "RTL",
  "LOITER",
  "TAKEOFF",
  "AVOID_ADSB",
  "GUIDED",
  "INITIALISING",
  "QSTABILIZE",
  "QHOVER",
  "QLOITER",
  "QLAND",
  "QRTL",
  "QAUTOTUNE",
  "QACRO",
  "THERMAL",
  "LOITERALTQLAND",
  "AUTOLAND",
];

describe("flight modes", () => {
  it("describes the modes we fly in plain words", () => {
    expect(modeDescription("QHOVER")).toBe("Hover, holds altitude");
    expect(modeDescription("QLAND")).toBe("Landing straight down");
    expect(modeDescription("QRTL")).toBe("Returning home to land");
    expect(modeDescription("RTL")).toBe("Flying home to circle there");
  });

  it("describes every ArduPlane mode except the two the docs do not cover", () => {
    const missing = PYMAVLINK_PLANE_MODES.filter((mode) => modeDescription(mode) === null);
    expect(missing).toEqual(["AVOID_ADSB", "AUTOLAND"]);
    for (const name of Object.keys(MODE_DESCRIPTIONS)) {
      expect(PYMAVLINK_PLANE_MODES).toContain(name);
    }
  });

  it("shows nothing for unknown names", () => {
    expect(modeDescription("Mode(99)")).toBeNull();
    expect(modeDescription("toString")).toBeNull();
    expect(modeDescription(null)).toBeNull();
  });
});

describe("states", () => {
  it("names the VTOL state", () => {
    expect(vtolText("multicopter")).toBe("Multicopter");
    expect(vtolText("fixed_wing")).toBe("Fixed wing");
    expect(vtolText("transition_to_fixed_wing")).toBe("Transition to fixed wing");
    expect(vtolText("transition_to_multicopter")).toBe("Transition to multicopter");
    expect(vtolText("undefined")).toBeNull();
    expect(vtolText(null)).toBeNull();
  });

  it("names the landed state", () => {
    expect(landedText("on_ground")).toBe("On ground");
    expect(landedText("in_air")).toBe("In air");
    expect(landedText("takeoff")).toBe("Taking off");
    expect(landedText("landing")).toBe("Landing");
    expect(landedText("undefined")).toBeNull();
  });
});
