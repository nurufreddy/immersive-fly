// Draws the HUD on a fake canvas in every state. The fake throws on NaN or Infinity, so
// these tests catch drawing math that would silently draw nothing in a browser.

import { describe, expect, it } from "vitest";
import { drawHud } from "../src/draw/hud";
import { computeLayout } from "../src/layout";
import { HudModel } from "../src/model";
import { type FrameOptions, fakeCanvas, fixtureLines, frameText } from "./helpers";

const URL = "ws://127.0.0.1:8765";

function draw(model: HudModel, t: number, width = 1440, height = 900): string {
  const canvas = fakeCanvas();
  drawHud(canvas.ctx, computeLayout(width, height), model.view(t), t);
  expect(canvas.calls()).toBeGreaterThan(100);
  return canvas.text();
}

function drawFrame(options: FrameOptions, width = 1440, height = 900): string {
  const model = new HudModel(URL, 0);
  model.setStatus("open", 0);
  model.receive(frameText(options), 1);
  model.tick(1);
  return draw(model, 1, width, height);
}

describe("drawHud", () => {
  it("draws the mode, its meaning, the readouts and the chips", () => {
    const text = drawFrame({
      values: { armed: true, altitude_rel_m: 9.14, airspeed_m_s: 4.02, landed_state: "in_air" },
    });
    for (const expected of [
      "QHOVER",
      "Hover, holds altitude",
      "ARMED",
      "Multicopter  ·  In air",
      "SIMULATOR",
      "LINK",
      "AIRSPEED",
      "ALTITUDE",
      "9.1",
      "4.0",
    ]) {
      expect(text).toContain(expected);
    }
    expect(text).not.toContain("LINK LOST");
  });

  it("draws LINK LOST in front of everything", () => {
    const text = drawFrame({ link: { connected: false, lost: true, heartbeat_age_s: 4 } });
    expect(text).toContain("LINK LOST");
    expect(text).toContain("no connection to the simulator");
  });

  it("draws BRIDGE OFFLINE and dashes before any data", () => {
    const model = new HudModel(URL, 0);
    model.setStatus("closed", 0);
    const text = draw(model, 5);
    expect(text).toContain("BRIDGE OFFLINE");
    expect(text).toContain("--");
  });

  it("leaves out the simulator chip for the real aircraft", () => {
    expect(drawFrame({ source: "vehicle" })).not.toContain("SIMULATOR");
  });

  it("draws the battery when it is known", () => {
    const text = drawFrame({
      values: { battery_voltage_v: 12.43, battery_remaining_percent: 22 },
    });
    expect(text).toContain("22%");
    expect(text).toContain("12.4 V");
    expect(drawFrame({})).toContain("No data");
  });

  const extremes: Array<[string, FrameOptions]> = [
    ["upside down", { values: { roll_rad: Math.PI, pitch_rad: 0 } }],
    ["nose straight up", { values: { pitch_rad: Math.PI / 2 } }],
    ["nose straight down", { values: { roll_rad: -1.2, pitch_rad: -Math.PI / 2 } }],
    ["very high and fast", { values: { altitude_rel_m: 12345, airspeed_m_s: 88.8 } }],
    ["below home", { values: { altitude_rel_m: -42.5, climb_rate_m_s: -9 } }],
    ["fast climb", { values: { climb_rate_m_s: 30, throttle_percent: 100 } }],
    ["heading near north", { values: { yaw_rad: -0.001, heading_rad: 6.2831 } }],
    [
      "everything unknown",
      {
        values: {
          roll_rad: null,
          pitch_rad: null,
          yaw_rad: null,
          heading_rad: null,
          airspeed_m_s: null,
          groundspeed_m_s: null,
          climb_rate_m_s: null,
          throttle_percent: null,
          altitude_rel_m: null,
          flight_mode: null,
          armed: null,
          vtol_state: null,
          landed_state: null,
        },
      },
    ],
    ["a long mode name", { values: { flight_mode: "LOITERALTQLAND" } }],
    ["a mode pymavlink does not know", { values: { flight_mode: "Mode(42)" } }],
  ];

  it.each(extremes)("draws %s without errors", (_name, options) => {
    expect(() => drawFrame(options)).not.toThrow();
  });

  it.each([
    [1920, 1080],
    [1024, 768],
    [800, 1280],
    [390, 844],
    [3840, 2160],
  ])("draws at %i x %i", (width, height) => {
    expect(drawFrame({ values: { roll_rad: 0.3, pitch_rad: -0.2 } }, width, height)).toContain(
      "QHOVER",
    );
  });

  it("draws every frame of the recorded flight", () => {
    const lines = fixtureLines();
    const first = JSON.parse(lines[0] ?? "{}") as { time_monotonic_s: number };
    const model = new HudModel(URL, 0);
    model.setStatus("open", 0);
    let text = "";
    for (const line of lines) {
      const t =
        (JSON.parse(line) as { time_monotonic_s: number }).time_monotonic_s -
        first.time_monotonic_s;
      model.receive(line, t);
      model.tick(t);
      text = draw(model, t);
    }
    expect(text).toContain("LINK LOST");
  });
});
