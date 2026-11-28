import { describe, expect, it } from "vitest";
import { config } from "../src/config";
import { HudModel } from "../src/model";
import { wrapTwoPi } from "../src/smoothing";
import { fixtureLines, frameText } from "./helpers";

const URL = "ws://127.0.0.1:8765";
const deg = (d: number): number => (d * Math.PI) / 180;

/** A model with an open connection and one frame received at time t. */
function liveModel(t = 1, options: Parameters<typeof frameText>[0] = {}): HudModel {
  const model = new HudModel(URL, 0);
  model.setStatus("open", 0.5);
  model.receive(frameText(options), t);
  model.tick(t);
  return model;
}

describe("alerts before the first frame", () => {
  it("says CONNECTING, then BRIDGE OFFLINE when the bridge does not answer", () => {
    const model = new HudModel(URL, 0);
    model.setStatus("connecting", 0);
    expect(model.view(0.5).alert?.title).toBe("CONNECTING");
    model.setStatus("closed", 0.6);
    expect(model.view(1.5).alert?.title).toBe("CONNECTING");
    const offline = model.view(config.connectingGraceS + 0.1).alert;
    expect(offline?.title).toBe("BRIDGE OFFLINE");
    expect(offline?.level).toBe("warning");
    expect(offline?.detail).toContain(URL);
  });

  it("says NO DATA when the connection is open but nothing arrives", () => {
    const model = new HudModel(URL, 0);
    model.setStatus("open", 0.2);
    expect(model.view(0.5).alert?.title).toBe("CONNECTING");
    expect(model.view(0.2 + config.feedAlertAfterS + 0.1).alert?.title).toBe("NO DATA");
  });

  it("shows unknown values as unknown and not live", () => {
    const view = new HudModel(URL, 0).view(0.1);
    expect(view.airspeed).toEqual({ value: null, live: false });
    expect(view.mode).toBeNull();
    expect(view.armed).toBeNull();
    expect(view.attitudeLive).toBe(false);
    expect(view.linkOk).toBe(false);
  });
});

describe("a live frame", () => {
  it("shows no alert, and its values are live", () => {
    const model = liveModel(1, { values: { altitude_rel_m: 8.6, armed: true } });
    const view = model.view(1.05);
    expect(view.alert).toBeNull();
    expect(view.linkOk).toBe(true);
    expect(view.altitude).toEqual({ value: 8.6, live: true });
    expect(view.armed).toBe(true);
    expect(view.armedLive).toBe(true);
    expect(view.attitudeLive).toBe(true);
    expect(view.mode).toBe("QHOVER");
    expect(view.modeDetail).toBe("Hover, holds altitude");
    expect(view.vtol).toBe("Multicopter");
    expect(view.landed).toBe("On ground");
    expect(view.source).toBe("sitl");
  });

  it("greys out only the field that went stale", () => {
    const view = liveModel(1, { stale: ["airspeed_m_s"] }).view(1.05);
    expect(view.airspeed.live).toBe(false);
    expect(view.altitude.live).toBe(true);
  });

  it("greys out everything when frames stop, then says NO DATA", () => {
    const model = liveModel(1);
    expect(model.view(1 + config.feedStaleAfterS - 0.1).altitude.live).toBe(true);
    const quiet = model.view(1 + config.feedStaleAfterS + 0.1);
    expect(quiet.altitude.live).toBe(false);
    expect(quiet.alert).toBeNull();
    const alert = model.view(1 + config.feedAlertAfterS + 0.5).alert;
    expect(alert?.title).toBe("NO DATA");
    expect(alert?.detail).toContain("2.0 s");
  });

  it("says BRIDGE OFFLINE when the connection to the bridge closes", () => {
    const model = liveModel(1);
    model.setStatus("closed", 1.2);
    const alert = model.view(1.3).alert;
    expect(alert?.title).toBe("BRIDGE OFFLINE");
    expect(alert?.detail).toContain("Lost the connection");
  });
});

describe("LINK LOST", () => {
  it("when the bridge has no connection to the vehicle", () => {
    const view = liveModel(1, { link: { connected: false, lost: true, heartbeat_age_s: 3 } }).view(
      1.2,
    );
    expect(view.alert?.title).toBe("LINK LOST");
    expect(view.alert?.detail).toContain("no connection to the simulator");
    expect(view.alert?.detail).toContain("Last heartbeat 3.2 s ago.");
    expect(view.linkOk).toBe(false);
  });

  it("when heartbeats stopped, counting up between frames", () => {
    const model = liveModel(10, { link: { lost: true, heartbeat_age_s: 2.5 } });
    expect(model.view(10).alert?.detail).toBe("No heartbeat from the simulator for 2.5 s.");
    expect(model.view(10.4).alert?.detail).toBe("No heartbeat from the simulator for 2.9 s.");
  });

  it("before the first heartbeat, naming the real aircraft when that is the source", () => {
    const view = liveModel(1, {
      source: "vehicle",
      link: { lost: true, heartbeat_age_s: null },
    }).view(1);
    expect(view.alert?.detail).toBe("No heartbeat from the aircraft yet.");
  });
});

describe("messages that are not frames", () => {
  it("counts them and keeps the last good frame", () => {
    const model = liveModel(1, { values: { altitude_rel_m: 5 } });
    expect(model.receive("{oops", 1.1)).toBe(false);
    expect(model.invalidFrames).toBe(1);
    expect(model.lastError).toBe("not JSON");
    expect(model.view(1.2).altitude.value).toBe(5);
  });

  it("asks for an update when the bridge sends another frame version", () => {
    const model = new HudModel(URL, 0);
    model.setStatus("open", 0);
    const frame = JSON.parse(frameText()) as Record<string, unknown>;
    frame.version = 2;
    model.receive(JSON.stringify(frame), 0.1);
    const alert = model.view(0.2).alert;
    expect(alert?.title).toBe("UPDATE NEEDED");
    expect(alert?.detail).toContain("version 2");
    expect(alert?.detail).toContain("version 1");
    model.receive(frameText(), 0.3);
    expect(model.view(0.35).alert).toBeNull();
  });
});

describe("battery", () => {
  const level = (percent: number | null) =>
    liveModel(1, { values: { battery_remaining_percent: percent } }).view(1).batteryLevel;

  it("is unknown without a percentage, and colored by what is left", () => {
    expect(level(null)).toBe("unknown");
    expect(level(80)).toBe("ok");
    expect(level(config.battery.lowPercent + 1)).toBe("ok");
    expect(level(config.battery.lowPercent)).toBe("low");
    expect(level(config.battery.criticalPercent)).toBe("critical");
    expect(level(0)).toBe("critical");
  });
});

describe("smooth values", () => {
  it("glides between frames toward the newest value", () => {
    const model = new HudModel(URL, 0);
    model.setStatus("open", 0);
    model.receive(frameText({ values: { airspeed_m_s: 10 } }), 0);
    model.tick(0);
    model.receive(frameText({ values: { airspeed_m_s: 20 } }), 0.05);
    model.tick(0.066);
    const between = model.view(0.066).airspeed.value ?? 0;
    expect(between).toBeGreaterThan(10);
    expect(between).toBeLessThan(20);
    for (let t = 0.083; t < 1; t += 1 / 60) model.tick(t);
    expect(model.view(1).airspeed.value).toBeCloseTo(20, 1);
  });

  it("uses the 20 Hz yaw for the heading, and VFR_HUD heading without it", () => {
    const withYaw = liveModel(1, { values: { yaw_rad: deg(-4), heading_rad: deg(355) } }).view(1);
    expect(withYaw.heading.value).toBeCloseTo(wrapTwoPi(deg(-4)));
    const noYaw = liveModel(1, { values: { yaw_rad: null, heading_rad: deg(120) } }).view(1);
    expect(noYaw.heading.value).toBeCloseTo(deg(120));
  });
});

describe("a recorded SITL flight", () => {
  it("plays back with the right states, and ends with LINK LOST", () => {
    const lines = fixtureLines();
    const first = JSON.parse(lines[0] ?? "{}") as { time_monotonic_s: number };
    const model = new HudModel(URL, 0);
    model.setStatus("open", 0);
    let sawArmed = false;
    let sawLinkLost = false;
    let maxBank = 0;
    for (const line of lines) {
      const t =
        (JSON.parse(line) as { time_monotonic_s: number }).time_monotonic_s -
        first.time_monotonic_s;
      expect(model.receive(line, t)).toBe(true);
      model.tick(t);
      const view = model.view(t);
      if (view.armed === true && view.alert === null) sawArmed = true;
      if (view.alert?.title === "LINK LOST") sawLinkLost = true;
      maxBank = Math.max(maxBank, Math.abs(view.roll));
      expect(view.mode).toBe("QHOVER");
    }
    expect(sawArmed).toBe(true);
    expect(sawLinkLost).toBe(true);
    expect(maxBank).toBeGreaterThan(deg(12));
    expect(model.invalidFrames).toBe(0);
  });
});
