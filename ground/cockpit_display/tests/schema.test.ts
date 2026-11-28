// The display reads what the bridge writes: checks the reader against
// interfaces/telemetry.schema.json and against frames the bridge really sent.

import Ajv2020 from "ajv/dist/2020";
import { describe, expect, it } from "vitest";
import { FIELD_NAMES, readFrame } from "../src/telemetry";
import { fixtureLines, makeFrame, readSchema } from "./helpers";

const schema = readSchema();
// Strict mode, except strictTypes: that style rule wants "type": "object" next to every
// "properties", which the schema leaves out in $defs. The schema is valid 2020-12 as is.
const validate = new Ajv2020({ strict: true, strictTypes: false }).compile(schema);

function clone(value: unknown): Record<string, unknown> {
  return JSON.parse(JSON.stringify(value)) as Record<string, unknown>;
}

function fieldsOf(frame: Record<string, unknown>): Record<string, Record<string, unknown>> {
  return frame.fields as Record<string, Record<string, unknown>>;
}

describe("telemetry schema contract", () => {
  it("lists the same fields in the same order as the schema", () => {
    const fieldsSchema = (schema.properties as Record<string, Record<string, unknown>>).fields;
    expect(FIELD_NAMES).toEqual(fieldsSchema?.required);
  });

  it("reads every recorded bridge frame, and the schema accepts each one", () => {
    const lines = fixtureLines();
    expect(lines.length).toBeGreaterThan(100);
    for (const line of lines) {
      const data = JSON.parse(line) as unknown;
      expect(validate(data), JSON.stringify(validate.errors)).toBe(true);
      const result = readFrame(data);
      expect(result.ok).toBe(true);
      if (result.ok) expect(result.frame).toEqual(data);
    }
  });

  it("builds test frames that the schema accepts", () => {
    expect(validate(makeFrame())).toBe(true);
    const busy = makeFrame({
      values: { battery_voltage_v: 12.4, battery_remaining_percent: 76, armed: true },
      stale: ["airspeed_m_s"],
      link: { lost: true, heartbeat_age_s: null },
      source: "vehicle",
    });
    expect(validate(busy), JSON.stringify(validate.errors)).toBe(true);
  });

  const broken: Array<[string, (frame: Record<string, unknown>) => void]> = [
    ["a missing field", (f) => delete fieldsOf(f).roll_rad],
    ["a field without stale", (f) => delete fieldsOf(f).pitch_rad?.stale],
    [
      "a text value for a number",
      (f) => (fieldsOf(f).airspeed_m_s = { value: "fast", stale: false }),
    ],
    ["a number for a flag", (f) => (fieldsOf(f).armed = { value: 1, stale: false })],
    ["a number for the mode", (f) => (fieldsOf(f).flight_mode = { value: 18, stale: false })],
    ["stale as a string", (f) => (fieldsOf(f).heading_rad = { value: 1, stale: "no" })],
    ["no link", (f) => delete f.link],
    ["link.lost missing", (f) => delete (f.link as Record<string, unknown>).lost],
    ["an unknown source", (f) => (f.source = "replay")],
    ["the wrong type", (f) => (f.type = "status")],
    ["another version", (f) => (f.version = 2)],
    ["a negative time", (f) => (f.time_monotonic_s = -1)],
  ];

  it.each(broken)("rejects %s, like the schema", (_name, breakIt) => {
    const frame = clone(makeFrame());
    breakIt(frame);
    expect(validate(frame)).toBe(false);
    expect(readFrame(frame).ok).toBe(false);
  });

  const lenient: Array<[string, (frame: Record<string, unknown>) => void]> = [
    ["an extra key", (f) => (f.extra = true)],
    ["an extra field", (f) => (fieldsOf(f).new_field = { value: 1, stale: false })],
    ["an unknown vtol_state", (f) => (fieldsOf(f).vtol_state = { value: "tilting", stale: false })],
    ["a heading above 2 pi", (f) => (fieldsOf(f).heading_rad = { value: 7, stale: false })],
  ];

  it.each(lenient)("accepts %s on purpose, though the schema does not", (_name, change) => {
    const frame = clone(makeFrame());
    change(frame);
    expect(validate(frame)).toBe(false);
    expect(readFrame(frame).ok).toBe(true);
  });
});
