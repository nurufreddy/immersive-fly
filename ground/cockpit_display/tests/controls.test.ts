// The cockpit sticks (M6): the "controls" key, from reading it to the STICKS chip and the
// CONTROLS LOST capsule.

import Ajv2020 from "ajv/dist/2020";
import { describe, expect, it } from "vitest";
import { drawHud } from "../src/draw/hud";
import { computeLayout, type Rect } from "../src/layout";
import { HudModel } from "../src/model";
import { readFrame } from "../src/telemetry";
import { type FrameOptions, fakeCanvas, frameText, makeFrame, readSchema } from "./helpers";

const validate = new Ajv2020({ strict: true, strictTypes: false }).compile(readSchema());
const ACTIVE = { state: "active", detail: null } as const;
const LOST = { state: "lost", detail: "Unplugged: Extreme 3D" } as const;
const OFF = { state: "off", detail: "fly-controls stopped." } as const;
const REPLAY = { log: "bridge-20261128T205555Z.jsonl", position_s: 1, duration_s: 2 };

function withControls(controls: unknown): Record<string, unknown> {
  return { ...makeFrame(), controls };
}

function model(options: FrameOptions): HudModel {
  const m = new HudModel("ws://127.0.0.1:8765", 0);
  m.setStatus("open", 0);
  m.receive(frameText(options), 1);
  m.tick(1);
  return m;
}

function drawn(options: FrameOptions, width = 1440, height = 900): string {
  const canvas = fakeCanvas();
  drawHud(canvas.ctx, computeLayout(width, height), model(options).view(1), 1);
  return canvas.text();
}

describe("the controls key", () => {
  it.each([ACTIVE, LOST, OFF])("is read as it is, and the schema accepts it: %o", (controls) => {
    const frame = makeFrame({ controls });
    expect(validate(frame), JSON.stringify(validate.errors)).toBe(true);
    const result = readFrame(frame);
    expect(result.ok && result.frame).toEqual(frame);
  });

  it("is absent from frames without it", () => {
    const result = readFrame(makeFrame());
    expect(result.ok && "controls" in result.frame).toBe(false);
  });

  it.each([
    ["not an object", "active"],
    ["null", null],
    ["an unknown state", { state: "paused", detail: null }],
    ["no state", { detail: null }],
    ["no detail", { state: "active" }],
    ["a number for the detail", { state: "lost", detail: 3 }],
  ])("with %s is refused, like the schema", (_name, controls) => {
    expect(validate(withControls(controls))).toBe(false);
    expect(readFrame(withControls(controls)).ok).toBe(false);
  });

  it("with an extra key is accepted on purpose, though the schema does not", () => {
    const frame = withControls({ ...ACTIVE, rate_hz: 50 });
    expect(validate(frame)).toBe(false);
    expect(readFrame(frame).ok).toBe(true);
  });
});

describe("the sticks in the view", () => {
  it("shows active sticks, with no alert", () => {
    const view = model({ controls: ACTIVE }).view(1);
    expect(view.controls).toEqual({ state: "active", live: true });
    expect(view.controlsAlert).toBeNull();
  });

  it("says CONTROLS LOST with the reason from the bridge", () => {
    const view = model({ controls: LOST }).view(1);
    expect(view.controls).toEqual({ state: "lost", live: true });
    expect(view.controlsAlert).toEqual({
      level: "warning",
      title: "CONTROLS LOST",
      detail: "Unplugged: Extreme 3D",
    });
    expect(model({ controls: { state: "lost", detail: null } }).view(1).controlsAlert?.detail).toBe(
      "No stick input.",
    );
  });

  it("shows nothing when fly-controls is off, or the bridge has no controls", () => {
    for (const options of [{ controls: OFF }, {}]) {
      const view = model(options).view(1);
      expect(view.controls).toBeNull();
      expect(view.controlsAlert).toBeNull();
    }
  });

  it("leaves the warning to the alert in the middle when the link is lost", () => {
    const view = model({ controls: LOST, link: { lost: true } }).view(1);
    expect(view.alert?.title).toBe("LINK LOST");
    expect(view.controlsAlert).toBeNull();
    expect(view.controls?.state).toBe("lost");
  });

  it("greys the chip out when the frames stop", () => {
    const m = model({ controls: ACTIVE });
    expect(m.view(1.2).controls?.live).toBe(true);
    expect(m.view(1.6).controls?.live).toBe(false);
  });
});

describe("the sticks on the HUD", () => {
  it("draws the STICKS pill while active or lost, and nothing when off", () => {
    expect(drawn({ controls: ACTIVE })).toContain("STICKS");
    expect(drawn({ controls: ACTIVE })).not.toContain("CONTROLS LOST");
    // The top row keeps every chip: the sticks are in the bottom row, next to ARMED.
    for (const [width, height] of [
      [1440, 900],
      [1280, 720],
      [1024, 768],
    ] as const) {
      const text = drawn({ controls: ACTIVE }, width, height);
      for (const chip of ["SIMULATOR", "LINK", "STICKS", "ARMED", "Multicopter"]) {
        expect(text, `${chip} at ${width}x${height}`).toContain(chip);
      }
    }
    expect(drawn({ controls: LOST })).toContain("STICKS");
    expect(drawn({ controls: OFF })).not.toContain("STICKS");
    expect(drawn({})).not.toContain("STICKS");
  });

  it("draws CONTROLS LOST with the reason, and keeps the rest of the HUD", () => {
    const text = drawn({ controls: LOST, values: { altitude_rel_m: 9.14 } });
    expect(text).toContain("CONTROLS LOST");
    expect(text).toContain("Unplugged: Extreme 3D");
    expect(text).toContain("9.1");
    expect(text).toContain("QHOVER");
  });

  it("keeps the title on a phone, and draws both capsules during a replay", () => {
    expect(drawn({ controls: LOST }, 390, 844)).toContain("CONTROLS LOST");
    const both = drawn({ controls: LOST, replay: REPLAY });
    expect(both).toContain("CONTROLS LOST");
    expect(both).toContain("REPLAY");
  });

  it("keeps the capsule on screen, clear of the instruments and of REPLAY", () => {
    const overlap = (a: Rect, b: Rect) =>
      a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
    for (const [width, height] of [
      [1920, 1080],
      [1440, 900],
      [1280, 720],
      [1024, 768],
      [800, 1280],
      [390, 844],
    ] as const) {
      const l = computeLayout(width, height);
      const n = l.notice;
      expect(n.x >= 0 && n.y >= 0 && n.x + n.w <= width && n.y + n.h <= height).toBe(true);
      for (const other of [
        l.bottom,
        l.speedTape,
        l.altitudeTape,
        l.speedInfo,
        l.altitudeInfo,
        l.heading,
      ]) {
        expect(overlap(n, other), `${width}x${height}`).toBe(false);
      }
      // Lifted above REPLAY, as the HUD draws it when both show.
      const lifted = { ...n, y: n.y - l.replay.h - 1.2 * l.u };
      expect(overlap(lifted, l.replay), `${width}x${height}`).toBe(false);
    }
  });
});
