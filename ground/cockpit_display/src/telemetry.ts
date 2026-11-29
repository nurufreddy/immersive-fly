// Telemetry frames from the bridge (ground/bridge), version 1.
// interfaces/telemetry.schema.json is the contract. tests/schema.test.ts checks that
// readFrame accepts every frame the schema accepts and reads the same values.
//
// The reader is a little more lenient than the schema, so a small bridge change does not
// blank the display: unknown keys are ignored, an unknown vtol_state or landed_state
// becomes "undefined", and numbers and text lengths are not range checked (the HUD wraps
// angles itself and shortens text that does not fit).

export const FRAME_VERSION = 1;

export const VTOL_STATES = [
  "undefined",
  "transition_to_fixed_wing",
  "transition_to_multicopter",
  "multicopter",
  "fixed_wing",
] as const;
export type VtolState = (typeof VTOL_STATES)[number];

export const LANDED_STATES = ["undefined", "on_ground", "in_air", "takeoff", "landing"] as const;
export type LandedState = (typeof LANDED_STATES)[number];

export type Source = "sitl" | "vehicle";

/** One telemetry value. value is null when unknown. stale is true when it stopped updating. */
export interface Field<T> {
  readonly value: T | null;
  readonly stale: boolean;
}

export interface Fields {
  readonly roll_rad: Field<number>;
  readonly pitch_rad: Field<number>;
  readonly yaw_rad: Field<number>;
  readonly roll_rate_rad_s: Field<number>;
  readonly pitch_rate_rad_s: Field<number>;
  readonly yaw_rate_rad_s: Field<number>;
  readonly airspeed_m_s: Field<number>;
  readonly groundspeed_m_s: Field<number>;
  readonly climb_rate_m_s: Field<number>;
  readonly heading_rad: Field<number>;
  readonly throttle_percent: Field<number>;
  readonly altitude_rel_m: Field<number>;
  readonly battery_voltage_v: Field<number>;
  readonly battery_current_a: Field<number>;
  readonly battery_remaining_percent: Field<number>;
  readonly flight_mode: Field<string>;
  readonly armed: Field<boolean>;
  readonly vtol_state: Field<VtolState>;
  readonly landed_state: Field<LandedState>;
  /** Where the camera gimbal points: up or down from the horizon, positive up. null
   * on a vehicle without a gimbal. */
  readonly gimbal_pitch_rad: Field<number>;
  /** Left or right of the nose, positive right, -pi to pi. */
  readonly gimbal_yaw_rad: Field<number>;
}

export interface Link {
  /** The bridge has an open MAVLink connection. */
  readonly connected: boolean;
  /** No HEARTBEAT for more than 2 s, or none yet. */
  readonly lost: boolean;
  /** Seconds since the last HEARTBEAT, when the frame was sent. null before the first one. */
  readonly heartbeat_age_s: number | null;
}

/** Only in frames from fly-replay, which plays a recorded bridge log. */
export interface Replay {
  /** File name of the log, for example bridge-20261128T205555Z.jsonl. */
  readonly log: string;
  /** Seconds from the start of the log to the moment shown. */
  readonly position_s: number;
  /** Seconds from the start of the log to the last message from the vehicle. */
  readonly duration_s: number;
}

export const INPUT_STATES = ["active", "lost", "off"] as const;
export type InputState = (typeof INPUT_STATES)[number];

/**
 * An input the bridge passes to the simulator: the cockpit sticks ("controls", M6) or the
 * head tracker ("head", M7). Only in frames from a bridge connected to SITL.
 */
export interface InputStatus {
  /** active: the input is in use. lost: it stopped, so the bridge gave control back to the
   * radio (sticks) or centered the camera (head). off: there is no such input. */
  readonly state: InputState;
  /** Why it is lost or off, for example "Unplugged: Extreme 3D". null when active. */
  readonly detail: string | null;
}

export interface TelemetryFrame {
  readonly type: "telemetry";
  readonly version: typeof FRAME_VERSION;
  readonly time_monotonic_s: number;
  readonly time_unix_s: number;
  readonly source: Source;
  readonly link: Link;
  readonly fields: Fields;
  /** Present only when the frame comes from a recording, not a live vehicle. */
  readonly replay?: Replay;
  /** Present only when the bridge is connected to SITL (M6 cockpit controls). */
  readonly controls?: InputStatus;
  /** Present only when the bridge is connected to SITL (M7 head tracking). */
  readonly head?: InputStatus;
}

export type ParseResult =
  | { readonly ok: true; readonly frame: TelemetryFrame }
  | { readonly ok: false; readonly error: string; readonly version: number | null };

type Kind = "number" | "text" | "flag" | "vtol" | "landed";

/** Every field, in the order of the schema's required list, and the type of its value. */
const FIELD_KINDS = {
  roll_rad: "number",
  pitch_rad: "number",
  yaw_rad: "number",
  roll_rate_rad_s: "number",
  pitch_rate_rad_s: "number",
  yaw_rate_rad_s: "number",
  airspeed_m_s: "number",
  groundspeed_m_s: "number",
  climb_rate_m_s: "number",
  heading_rad: "number",
  throttle_percent: "number",
  altitude_rel_m: "number",
  battery_voltage_v: "number",
  battery_current_a: "number",
  battery_remaining_percent: "number",
  flight_mode: "text",
  armed: "flag",
  vtol_state: "vtol",
  landed_state: "landed",
  gimbal_pitch_rad: "number",
  gimbal_yaw_rad: "number",
} as const satisfies Record<keyof Fields, Kind>;

export const FIELD_NAMES = Object.keys(FIELD_KINDS) as ReadonlyArray<keyof Fields>;

/** Parse one WebSocket message from the bridge. */
export function parseFrame(text: string): ParseResult {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    return fail("not JSON");
  }
  return readFrame(data);
}

/** Check a decoded JSON value and return it as a frame. */
export function readFrame(data: unknown): ParseResult {
  if (!isRecord(data)) return fail("not a JSON object");
  if (data.type !== "telemetry") return fail('type is not "telemetry"');
  if (data.version !== FRAME_VERSION) {
    const version = typeof data.version === "number" ? data.version : null;
    return fail(`version is ${String(data.version)}, this display reads ${FRAME_VERSION}`, version);
  }
  if (!isTime(data.time_monotonic_s)) return fail("time_monotonic_s is not a time");
  if (!isTime(data.time_unix_s)) return fail("time_unix_s is not a time");
  if (data.source !== "sitl" && data.source !== "vehicle") return fail("source is unknown");

  const link = data.link;
  if (!isRecord(link)) return fail("link is missing");
  if (typeof link.connected !== "boolean") return fail("link.connected is not a boolean");
  if (typeof link.lost !== "boolean") return fail("link.lost is not a boolean");
  const age = link.heartbeat_age_s;
  if (age !== null && !isTime(age)) return fail("link.heartbeat_age_s is not a time");

  let replay: Replay | undefined;
  if (data.replay !== undefined) {
    const r = data.replay;
    if (
      !isRecord(r) ||
      typeof r.log !== "string" ||
      !isTime(r.position_s) ||
      !isTime(r.duration_s)
    ) {
      return fail("replay is not a valid replay key");
    }
    replay = { log: r.log, position_s: r.position_s, duration_s: r.duration_s };
  }

  const controls = readInput(data.controls);
  if (controls === null) return fail("controls is not a valid controls key");
  const head = readInput(data.head);
  if (head === null) return fail("head is not a valid head key");

  const rawFields = data.fields;
  if (!isRecord(rawFields)) return fail("fields is missing");
  const fields: Record<string, Field<unknown>> = {};
  for (const name of FIELD_NAMES) {
    const field = readField(rawFields[name], FIELD_KINDS[name]);
    if (field === null) return fail(`field ${name} is missing or has the wrong type`);
    fields[name] = field;
  }

  return {
    ok: true,
    frame: {
      type: "telemetry",
      version: FRAME_VERSION,
      time_monotonic_s: data.time_monotonic_s,
      time_unix_s: data.time_unix_s,
      source: data.source,
      link: { connected: link.connected, lost: link.lost, heartbeat_age_s: age },
      fields: fields as unknown as Fields,
      ...(replay === undefined ? {} : { replay }),
      ...(controls === undefined ? {} : { controls }),
      ...(head === undefined ? {} : { head }),
    },
  };
}

/** An optional input status key: undefined when absent, null when it is not valid. */
function readInput(raw: unknown): InputStatus | undefined | null {
  if (raw === undefined) return undefined;
  if (
    !isRecord(raw) ||
    typeof raw.state !== "string" ||
    !(INPUT_STATES as readonly string[]).includes(raw.state) ||
    (raw.detail !== null && typeof raw.detail !== "string")
  ) {
    return null;
  }
  return { state: raw.state as InputState, detail: raw.detail };
}

function readField(raw: unknown, kind: Kind): Field<unknown> | null {
  if (!isRecord(raw) || typeof raw.stale !== "boolean") return null;
  const value = raw.value;
  if (value === null) return { value: null, stale: raw.stale };
  switch (kind) {
    case "number":
      return typeof value === "number" && Number.isFinite(value)
        ? { value, stale: raw.stale }
        : null;
    case "text":
      return typeof value === "string" ? { value, stale: raw.stale } : null;
    case "flag":
      return typeof value === "boolean" ? { value, stale: raw.stale } : null;
    case "vtol":
      return typeof value === "string"
        ? { value: oneOf(VTOL_STATES, value), stale: raw.stale }
        : null;
    case "landed":
      return typeof value === "string"
        ? { value: oneOf(LANDED_STATES, value), stale: raw.stale }
        : null;
  }
}

function oneOf<T extends string>(allowed: readonly T[], value: string): T | "undefined" {
  return (allowed as readonly string[]).includes(value) ? (value as T) : "undefined";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isTime(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function fail(error: string, version: number | null = null): ParseResult {
  return { ok: false, error, version };
}
