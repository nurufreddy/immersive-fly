// Head tracking and the camera gimbal (M7): the "head" key and the gimbal fields, from
// reading them to the HEAD pill and the camera line under the status chips.

import Ajv2020 from "ajv/dist/2020";
import { describe, expect, it } from "vitest";
import { drawHud } from "../src/draw/hud";
import { cameraText } from "../src/format";
import { computeLayout, type Rect } from "../src/layout";
import { HudModel } from "../src/model";
import { readFrame } from "../src/telemetry";
import { type FrameOptions, fakeCanvas, frameText, makeFrame, readSchema } from "./helpers";

const validate = new Ajv2020({ strict: true, strictTypes: false }).compile(readSchema());
const DEG = Math.PI / 180;
const ACTIVE = { state: "active", detail: null } as const;
const LOST = { state: "lost", detail: "No head angles from the head tracker." } as const;
const OFF = { state: "off", detail: "fly-look stopped." } as const;
const LOOKING = { gimbal_yaw_rad: 35 * DEG, gimbal_pitch_rad: -20 * DEG };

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

describe("the head key and the gimbal fields", () => {
  it.each([ACTIVE, LOST, OFF])("reads the head key as it is, like the schema: %o", (head) => {
    const frame = makeFrame({ head });
    expect(validate(frame), JSON.stringify(validate.errors)).toBe(true);
    const result = readFrame(frame);
    expect(result.ok && result.frame).toEqual(frame);
  });

  it.each([
    ["not an object", "active"],
    ["an unknown state", { state: "looking", detail: null }],
    ["no detail", { state: "active" }],
  ])("refuses a head key with %s, like the schema", (_name, head) => {
    const frame = { ...makeFrame(), head };
    expect(validate(frame)).toBe(false);
    expect(readFrame(frame).ok).toBe(false);
  });

  it("reads where the camera points, and null on a vehicle without a gimbal", () => {
    const frame = makeFrame({ values: LOOKING });
    expect(validate(frame), JSON.stringify(validate.errors)).toBe(true);
    const result = readFrame(frame);
    expect(result.ok && result.frame.fields.gimbal_yaw_rad.value).toBeCloseTo(35 * DEG);
    const none = readFrame(makeFrame());
    expect(none.ok && none.frame.fields.gimbal_pitch_rad.value).toBeNull();
  });
});

describe("the camera and the head in the view", () => {
  it("has the camera direction only when the vehicle reports a gimbal", () => {
    const view = model({ values: LOOKING }).view(1);
    expect(view.camera?.yaw).toBeCloseTo(35 * DEG);
    expect(view.camera?.pitch).toBeCloseTo(-20 * DEG);
    expect(view.camera?.live).toBe(true);
    expect(model({}).view(1).camera).toBeNull();
  });

  it("greys the camera out when the gimbal stops reporting", () => {
    const view = model({ values: LOOKING, stale: ["gimbal_yaw_rad"] }).view(1);
    expect(view.camera?.live).toBe(false);
  });

  it("has the head tracker while it is active or lost, and nothing when off", () => {
    expect(model({ head: ACTIVE }).view(1).head).toEqual({ state: "active", live: true });
    expect(model({ head: LOST }).view(1).head).toEqual({ state: "lost", live: true });
    expect(model({ head: OFF }).view(1).head).toBeNull();
    expect(model({}).view(1).head).toBeNull();
  });
});

describe("the camera and the head on the HUD", () => {
  it("draws where the camera points under the chips", () => {
    const text = drawn({ values: LOOKING });
    expect(text).toContain("CAMERA");
    expect(text).toContain("35° right  ·  20° down");
    expect(drawn({})).not.toContain("CAMERA");
    expect(drawn({ values: { gimbal_yaw_rad: 0, gimbal_pitch_rad: 0 } })).toContain(
      "Straight ahead",
    );
  });

  it("draws the HEAD pill next to STICKS, and keeps every chip", () => {
    for (const [width, height] of [
      [1440, 900],
      [1280, 720],
      [1024, 768],
    ] as const) {
      const text = drawn(
        { values: LOOKING, head: ACTIVE, controls: { state: "active", detail: null } },
        width,
        height,
      );
      for (const part of ["SIMULATOR", "LINK", "ARMED", "STICKS", "HEAD", "CAMERA"]) {
        expect(text, `${part} at ${width}x${height}`).toContain(part);
      }
    }
    expect(drawn({ head: LOST })).toContain("HEAD");
    expect(drawn({ head: OFF })).not.toContain("HEAD");
  });

  it("keeps the angles on a phone", () => {
    const text = drawn({ values: LOOKING, head: ACTIVE }, 390, 844);
    expect(text).toContain("35° right");
    expect(text).toContain("HEAD");
  });

  it("keeps the camera line on screen and clear of the other parts", () => {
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
      const r = l.camera;
      expect(r.x >= 0 && r.y >= 0 && r.x + r.w <= width && r.y + r.h <= height).toBe(true);
      for (const other of [
        l.status,
        l.mode,
        l.heading,
        l.speedCaption,
        l.altitudeCaption,
        l.speedTape,
        l.altitudeTape,
      ]) {
        expect(overlap(r, other), `${width}x${height}`).toBe(false);
      }
    }
  });
});

describe("the camera in words", () => {
  it("says which way and how far", () => {
    expect(cameraText(0, 0)).toBe("Straight ahead");
    expect(cameraText(0.4 * DEG, -0.4 * DEG)).toBe("Straight ahead");
    expect(cameraText(35 * DEG, -20 * DEG)).toBe("35° right  ·  20° down");
    expect(cameraText(-10 * DEG, 0)).toBe("10° left");
    expect(cameraText(0, 15 * DEG)).toBe("15° up");
    expect(cameraText(-180 * DEG, 0)).toBe("180° left");
  });
});
