// Shared test helpers: the recorded fixture, a frame builder, and a fake canvas.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { FIELD_NAMES, type Fields } from "../src/telemetry";

/**
 * Frames the bridge sent during a SITL flight: QHOVER takeoff to 9 m, banks of 16 degrees
 * each way, a turn through north, a climb, then the simulator was stopped (LINK LOST).
 * Every fourth frame, so 5 per second. Recorded before the simulator had a gimbal, so the
 * two gimbal fields are null and stale, as the bridge sends them for a vehicle without one.
 * See README.md.
 */
export const FIXTURE_PATH = fileURLToPath(
  new URL("./fixtures/sitl_hover_flight.frames.jsonl", import.meta.url),
);

export const SCHEMA_PATH = fileURLToPath(
  new URL("../../../interfaces/telemetry.schema.json", import.meta.url),
);

export function fixtureLines(): string[] {
  return readFileSync(FIXTURE_PATH, "utf8")
    .split("\n")
    .filter((line) => line.trim() !== "");
}

export function readSchema(): Record<string, unknown> {
  return JSON.parse(readFileSync(SCHEMA_PATH, "utf8")) as Record<string, unknown>;
}

type FieldName = keyof Fields;

const DEFAULTS: Record<FieldName, unknown> = {
  roll_rad: 0,
  pitch_rad: 0,
  yaw_rad: 0,
  roll_rate_rad_s: 0,
  pitch_rate_rad_s: 0,
  yaw_rate_rad_s: 0,
  airspeed_m_s: 0,
  groundspeed_m_s: 0,
  climb_rate_m_s: 0,
  heading_rad: 0,
  throttle_percent: 0,
  altitude_rel_m: 0,
  battery_voltage_v: null,
  battery_current_a: null,
  battery_remaining_percent: null,
  flight_mode: "QHOVER",
  armed: false,
  vtol_state: "multicopter",
  landed_state: "on_ground",
  gimbal_pitch_rad: null,
  gimbal_yaw_rad: null,
};

export interface FrameOptions {
  readonly values?: Partial<Record<FieldName, unknown>>;
  readonly stale?: readonly FieldName[];
  readonly link?: Partial<{ connected: boolean; lost: boolean; heartbeat_age_s: number | null }>;
  readonly source?: "sitl" | "vehicle";
  readonly time?: number;
  /** Adds the "replay" key that fly-replay puts in its frames. */
  readonly replay?: { log: string; position_s: number; duration_s: number };
  /** Adds the "controls" key that a bridge connected to SITL puts in its frames. */
  readonly controls?: { state: "active" | "lost" | "off"; detail: string | null };
  /** Adds the "head" key that a bridge connected to SITL puts in its frames. */
  readonly head?: { state: "active" | "lost" | "off"; detail: string | null };
}

/** A frame as the bridge would send it, as a plain object. Valid against the schema. */
export function makeFrame(options: FrameOptions = {}): Record<string, unknown> {
  const fields: Record<string, { value: unknown; stale: boolean }> = {};
  for (const name of FIELD_NAMES) {
    const given = options.values?.[name];
    fields[name] = {
      value: given === undefined ? DEFAULTS[name] : given,
      stale: options.stale?.includes(name) ?? false,
    };
  }
  const time = options.time ?? 100;
  return {
    type: "telemetry",
    version: 1,
    time_monotonic_s: time,
    time_unix_s: 1_800_000_000 + time,
    source: options.source ?? "sitl",
    link: { connected: true, lost: false, heartbeat_age_s: 0.2, ...options.link },
    fields,
    ...(options.replay === undefined ? {} : { replay: { ...options.replay } }),
    ...(options.controls === undefined ? {} : { controls: { ...options.controls } }),
    ...(options.head === undefined ? {} : { head: { ...options.head } }),
  };
}

export function frameText(options: FrameOptions = {}): string {
  return JSON.stringify(makeFrame(options));
}

export interface FakeCanvas {
  readonly ctx: CanvasRenderingContext2D;
  /** Everything drawn with fillText, joined: "LINK LOST", "QHOVER", "9.1" and so on. */
  text(): string;
  calls(): number;
}

/**
 * A stand-in for a browser canvas context. It accepts every drawing call, measures text
 * roughly, records the text drawn, and throws on any number that is not finite, so a NaN
 * in the drawing math fails the test instead of drawing nothing.
 */
export function fakeCanvas(): FakeCanvas {
  const texts: string[] = [];
  let count = 0;
  const state: Record<string | symbol, unknown> = {
    font: "10px sans-serif",
    textAlign: "start",
    textBaseline: "alphabetic",
    globalAlpha: 1,
    lineWidth: 1,
  };
  const stack: Array<Record<string | symbol, unknown>> = [];
  const gradient = {
    addColorStop(offset: number) {
      if (!Number.isFinite(offset) || offset < 0 || offset > 1) {
        throw new Error(`addColorStop offset ${offset}`);
      }
    },
  };
  const fontSize = (): number => {
    const match = /([\d.]+)px/.exec(String(state.font));
    return match ? Number(match[1]) : 10;
  };
  const methods: Record<string, (...args: unknown[]) => unknown> = {
    save: () => {
      stack.push({ ...state });
    },
    restore: () => {
      const saved = stack.pop();
      if (saved) Object.assign(state, saved);
    },
    measureText: (text: unknown) => ({ width: String(text).length * fontSize() * 0.56 }),
    fillText: (text: unknown) => {
      texts.push(String(text));
    },
    createLinearGradient: () => gradient,
    createRadialGradient: () => gradient,
  };
  const check = (name: string, args: unknown[]): void => {
    for (const arg of args) {
      if (typeof arg === "number" && !Number.isFinite(arg)) {
        throw new Error(`${name} got ${arg}`);
      }
    }
  };
  const ctx = new Proxy(state, {
    get(target, prop) {
      if (typeof prop === "string" && prop in methods) {
        return (...args: unknown[]) => {
          count += 1;
          check(prop, args);
          return methods[prop]?.(...args);
        };
      }
      if (prop in target) return target[prop];
      return (...args: unknown[]) => {
        count += 1;
        check(String(prop), args);
      };
    },
    set(target, prop, value) {
      if (typeof value === "number" && !Number.isFinite(value)) {
        throw new Error(`${String(prop)} set to ${value}`);
      }
      target[prop] = value;
      return true;
    },
  });
  return {
    ctx: ctx as unknown as CanvasRenderingContext2D,
    text: () => texts.join(""),
    calls: () => count,
  };
}
