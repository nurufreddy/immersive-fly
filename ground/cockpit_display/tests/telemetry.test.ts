import { describe, expect, it } from "vitest";
import { FRAME_VERSION, parseFrame } from "../src/telemetry";
import { frameText, makeFrame } from "./helpers";

describe("parseFrame", () => {
  it("reads a frame", () => {
    const result = parseFrame(frameText({ values: { altitude_rel_m: 8.6, armed: true } }));
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.frame.version).toBe(FRAME_VERSION);
    expect(result.frame.fields.altitude_rel_m).toEqual({ value: 8.6, stale: false });
    expect(result.frame.fields.armed.value).toBe(true);
    expect(result.frame.source).toBe("sitl");
  });

  it("keeps null values and stale flags", () => {
    const result = parseFrame(
      frameText({ values: { airspeed_m_s: null }, stale: ["altitude_rel_m"] }),
    );
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.frame.fields.airspeed_m_s).toEqual({ value: null, stale: false });
    expect(result.frame.fields.altitude_rel_m.stale).toBe(true);
  });

  it("reads a link with no heartbeat yet", () => {
    const result = parseFrame(frameText({ link: { lost: true, heartbeat_age_s: null } }));
    expect(result.ok && result.frame.link).toEqual({
      connected: true,
      lost: true,
      heartbeat_age_s: null,
    });
  });

  it("reports text that is not JSON", () => {
    expect(parseFrame("{not json")).toEqual({ ok: false, error: "not JSON", version: null });
  });

  it("reports another frame version, so the HUD can say which", () => {
    const frame = makeFrame();
    frame.version = 2;
    const result = parseFrame(JSON.stringify(frame));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.version).toBe(2);
  });

  it("turns an unknown landed_state into undefined", () => {
    const frame = makeFrame();
    (frame.fields as Record<string, unknown>).landed_state = { value: "parked", stale: false };
    const result = parseFrame(JSON.stringify(frame));
    expect(result.ok && result.frame.fields.landed_state.value).toBe("undefined");
  });

  it("rejects arrays and other JSON values", () => {
    for (const text of ["[]", "null", "42", '"telemetry"']) {
      expect(parseFrame(text).ok).toBe(false);
    }
  });
});
