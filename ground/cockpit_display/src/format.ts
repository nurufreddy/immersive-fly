// Text for the HUD. Values arrive in SI units (radians, m, m/s) and become display text here.

import type { LandedState, VtolState } from "./telemetry";

/** Shown in place of a number that is unknown. */
export const UNKNOWN = "--";

const DEG_PER_RAD = 180 / Math.PI;

export function degrees(radians: number): number {
  return radians * DEG_PER_RAD;
}

/** A number with a fixed count of decimals, without the "-0.0" that rounding can make. */
export function fixed(value: number, decimals: number): string {
  const text = value.toFixed(decimals);
  return Number(text) === 0 ? (0).toFixed(decimals) : text;
}

/** A readout split into a large whole part and a smaller decimal part: 12.4 is "12" and ".4". */
export interface Readout {
  readonly whole: string;
  readonly fraction: string;
}

/** Speed and altitude readouts: one decimal, none from 1000 up (there is no room). */
export function readout(value: number | null): Readout {
  if (value === null) return { whole: UNKNOWN, fraction: "" };
  if (Math.abs(value) >= 999.95) return { whole: fixed(value, 0), fraction: "" };
  const text = fixed(value, 1);
  const dot = text.indexOf(".");
  return { whole: text.slice(0, dot), fraction: text.slice(dot) };
}

/** A climb rate with its sign: "+0.4", "-1.2", "0.0". */
export function signed(value: number | null, decimals = 1): string {
  if (value === null) return UNKNOWN;
  const text = fixed(value, decimals);
  return Number(text) > 0 ? `+${text}` : text;
}

/** One decimal, or UNKNOWN. */
export function oneDecimal(value: number | null): string {
  return value === null ? UNKNOWN : fixed(value, 1);
}

/** Heading in whole degrees with three digits, like a compass: "005", "356". */
export function heading(radians: number | null): string {
  if (radians === null) return UNKNOWN;
  const deg = Math.round(degrees(radians)) % 360;
  return String(deg < 0 ? deg + 360 : deg).padStart(3, "0");
}

export function percent(value: number | null): string {
  return value === null ? UNKNOWN : `${Math.round(value)}%`;
}

/** Seconds for a short wait: "0.8 s", "3.4 s", "12 s", "2 min". */
export function duration(seconds: number): string {
  if (seconds < 9.95) return `${fixed(seconds, 1)} s`;
  if (seconds < 119.5) return `${Math.round(seconds)} s`;
  return `${Math.floor(seconds / 60)} min`;
}

/**
 * What each ArduPlane flight mode does, in a few words. Names are pymavlink's.
 * Checked against the ArduPilot Plane docs (ardupilot.org/plane/docs/flight-modes.html).
 * A mode that is not listed shows its name only.
 */
export const MODE_DESCRIPTIONS: Readonly<Record<string, string>> = {
  MANUAL: "No stabilization",
  CIRCLE: "Circling, holds altitude",
  STABILIZE: "Levels when the sticks are released",
  TRAINING: "Roll and pitch are limited",
  ACRO: "Sticks set the rotation rate",
  FBWA: "Holds the roll and pitch you set",
  FBWB: "Holds altitude, throttle sets speed",
  CRUISE: "Holds altitude and track",
  AUTOTUNE: "Tuning roll and pitch control",
  AUTO: "Flying the mission",
  RTL: "Flying home to circle there",
  LOITER: "Circling the loiter point",
  TAKEOFF: "Climbing out to takeoff altitude",
  GUIDED: "Flying to a point it was sent to",
  INITIALISING: "Starting up",
  QSTABILIZE: "Hover, levels itself",
  QHOVER: "Hover, holds altitude",
  QLOITER: "Hover, holds position",
  QLAND: "Landing straight down",
  QRTL: "Returning home to land",
  QAUTOTUNE: "Tuning hover control",
  QACRO: "Hover, sticks set the rotation rate",
  THERMAL: "Circling to find rising air",
  LOITERALTQLAND: "Descending, then landing vertically",
};

export function modeDescription(mode: string | null): string | null {
  if (mode === null) return null;
  return Object.hasOwn(MODE_DESCRIPTIONS, mode) ? (MODE_DESCRIPTIONS[mode] ?? null) : null;
}

export function vtolText(state: VtolState | null): string | null {
  switch (state) {
    case "multicopter":
      return "Multicopter";
    case "fixed_wing":
      return "Fixed wing";
    case "transition_to_fixed_wing":
      return "Transition to fixed wing";
    case "transition_to_multicopter":
      return "Transition to multicopter";
    default:
      return null;
  }
}

export function landedText(state: LandedState | null): string | null {
  switch (state) {
    case "on_ground":
      return "On ground";
    case "in_air":
      return "In air";
    case "takeoff":
      return "Taking off";
    case "landing":
      return "Landing";
    default:
      return null;
  }
}
