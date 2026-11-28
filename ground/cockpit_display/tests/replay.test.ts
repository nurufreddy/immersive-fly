// Frames from fly-replay: the "replay" key, from reading it to drawing the capsule.

import Ajv2020 from "ajv/dist/2020";
import { describe, expect, it } from "vitest";
import { drawHud } from "../src/draw/hud";
import { clock, logStartUnixS, recordedAt } from "../src/format";
import { computeLayout, type Rect } from "../src/layout";
import { HudModel } from "../src/model";
import { readFrame } from "../src/telemetry";
import { fakeCanvas, frameText, makeFrame, readSchema } from "./helpers";

const REPLAY = { log: "bridge-20261128T205555Z.jsonl", position_s: 164.2, duration_s: 2037.6 };
const validate = new Ajv2020({ strict: true, strictTypes: false }).compile(readSchema());

function withReplay(replay: unknown): Record<string, unknown> {
  return { ...makeFrame(), replay };
}

describe("the replay key", () => {
  it("is read as it is, and the schema accepts it", () => {
    const frame = makeFrame({ replay: REPLAY });
    expect(validate(frame), JSON.stringify(validate.errors)).toBe(true);
    const result = readFrame(frame);
    expect(result.ok && result.frame).toEqual(frame);
  });

  it("is absent from live frames", () => {
    const result = readFrame(makeFrame());
    expect(result.ok && "replay" in result.frame).toBe(false);
  });

  it.each([
    ["not an object", "yes"],
    ["null", null],
    ["a negative position", { ...REPLAY, position_s: -1 }],
    ["no log name", { position_s: 1, duration_s: 2 }],
    ["no duration", { log: "x.jsonl", position_s: 1 }],
    ["a text duration", { ...REPLAY, duration_s: "34:00" }],
  ])("with %s is refused, like the schema", (_name, replay) => {
    expect(validate(withReplay(replay))).toBe(false);
    expect(readFrame(withReplay(replay)).ok).toBe(false);
  });

  it("with an extra key is accepted on purpose, though the schema does not", () => {
    const frame = withReplay({ ...REPLAY, speed: 2 });
    expect(validate(frame)).toBe(false);
    expect(readFrame(frame).ok).toBe(true);
  });
});

describe("replay times", () => {
  it("shows positions like a media player", () => {
    expect(clock(0)).toBe("0:00");
    expect(clock(164.9)).toBe("2:44");
    expect(clock(2037.6)).toBe("33:57");
    expect(clock(3723)).toBe("1:02:03");
    expect(clock(-3)).toBe("0:00");
  });

  it("reads when a log started from its name", () => {
    expect(logStartUnixS("bridge-20261128T205555Z.jsonl")).toBe(
      Date.UTC(2026, 10, 28, 20, 55, 55) / 1000,
    );
    expect(logStartUnixS("bridge-20261128T205555Z-2.jsonl")).toBe(
      Date.UTC(2026, 10, 28, 20, 55, 55) / 1000,
    );
    for (const name of [
      "flight.jsonl",
      "bridge-20261328T205555Z.jsonl",
      "bridge-20261128T246000Z.jsonl",
    ]) {
      expect(logStartUnixS(name)).toBeNull();
    }
  });

  it("says when it was recorded in the viewer's time zone", () => {
    const start = Date.UTC(2026, 10, 28, 20, 55, 55) / 1000;
    // Some versions of Node's date library put a narrow no-break space before PM.
    const plain = (text: string) => text.replace(/\s/gu, " ");
    expect(plain(recordedAt(start, { locale: "en-US", timeZone: "UTC" }))).toBe("Nov 28, 8:55 PM");
    expect(plain(recordedAt(start, { locale: "en-US", timeZone: "America/New_York" }))).toBe(
      "Nov 28, 3:55 PM",
    );
  });
});

describe("the HUD during a replay", () => {
  function model(options: Parameters<typeof frameText>[0]): HudModel {
    const m = new HudModel("ws://127.0.0.1:8765", 0);
    m.setStatus("open", 0);
    m.receive(frameText(options), 1);
    m.tick(1);
    return m;
  }

  it("has a replay view with the position, the length and the start time", () => {
    expect(model({ replay: REPLAY }).view(1).replay).toEqual({
      log: REPLAY.log,
      startUnixS: Date.UTC(2026, 10, 28, 20, 55, 55) / 1000,
      positionS: 164.2,
      durationS: 2037.6,
    });
    expect(model({}).view(1).replay).toBeNull();
  });

  it("draws REPLAY with the position, and nothing of it when live", () => {
    const drawn = (options: Parameters<typeof frameText>[0], width = 1440, height = 900) => {
      const canvas = fakeCanvas();
      drawHud(canvas.ctx, computeLayout(width, height), model(options).view(1), 1);
      return canvas.text();
    };
    const text = drawn({ replay: REPLAY });
    expect(text).toContain("REPLAY");
    expect(text).toContain("2:44 / 33:57");
    expect(text).toContain("Recorded ");
    expect(drawn({})).not.toContain("REPLAY");
    // Another log name is shown as it is.
    expect(drawn({ replay: { ...REPLAY, log: "test-flight.jsonl" } })).toContain(
      "test-flight.jsonl",
    );
    // On a phone the label and the time stay.
    const phone = drawn({ replay: REPLAY }, 390, 844);
    expect(phone).toContain("REPLAY");
    expect(phone).toContain("2:44 / 33:57");
  });

  it("keeps the capsule on screen, clear of the tapes and the bottom row", () => {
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
      const r = l.replay;
      expect(r.x >= 0 && r.y >= 0 && r.x + r.w <= width && r.y + r.h <= height).toBe(true);
      for (const other of [
        l.bottom,
        l.speedTape,
        l.altitudeTape,
        l.speedInfo,
        l.altitudeInfo,
        l.heading,
      ]) {
        expect(overlap(r, other), `${width}x${height}`).toBe(false);
      }
    }
  });
});
