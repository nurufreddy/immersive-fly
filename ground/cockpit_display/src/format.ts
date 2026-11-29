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

/** A position in a recording, like a media player: "1:23", "12:05", "1:02:03". */
export function clock(seconds: number): string {
  const whole = Math.max(Math.floor(seconds), 0);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const secs = whole % 60;
  const ss = String(secs).padStart(2, "0");
  return hours > 0 ? `${hours}:${String(minutes).padStart(2, "0")}:${ss}` : `${minutes}:${ss}`;
}

const LOG_NAME = /^bridge-(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z(?:-\d+)?\.jsonl$/;

/**
 * When a bridge log started, from its name: bridge-20261128T205555Z.jsonl started on
 * 28 November 2026 at 20:55:55 UTC. Seconds since 1970, or null for another name.
 */
export function logStartUnixS(name: string): number | null {
  const m = LOG_NAME.exec(name);
  if (m === null) return null;
  const [year, month, day, hour, minute, second] = m.slice(1).map(Number) as [
    number,
    number,
    number,
    number,
    number,
    number,
  ];
  const ms = Date.UTC(year, month - 1, day, hour, minute, second);
  const date = new Date(ms);
  // Reject impossible dates such as month 13, which Date would roll over.
  if (date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  if (hour > 23 || minute > 59 || second > 59) return null;
  return ms / 1000;
}

/** "Nov 28, 3:55 PM": the date and time in the viewer's own language and time zone. */
export function recordedAt(
  unixS: number,
  options: { readonly locale?: string; readonly timeZone?: string } = {},
): string {
  return new Intl.DateTimeFormat(options.locale, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    ...(options.timeZone === undefined ? {} : { timeZone: options.timeZone }),
  }).format(new Date(unixS * 1000));
}

/**
 * Where the camera points, in words, from yaw (positive right) and pitch (positive up) in
 * radians: "35° right · 20° down", "10° left", or "Straight ahead" within half a degree.
 */
export function cameraText(yawRad: number, pitchRad: number): string {
  const yaw = Math.round(degrees(yawRad));
  const pitch = Math.round(degrees(pitchRad));
  const parts: string[] = [];
  if (yaw !== 0) parts.push(`${Math.abs(yaw)}° ${yaw > 0 ? "right" : "left"}`);
  if (pitch !== 0) parts.push(`${Math.abs(pitch)}° ${pitch > 0 ? "up" : "down"}`);
  return parts.length === 0 ? "Straight ahead" : parts.join("  ·  ");
}
