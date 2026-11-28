import { describe, expect, it } from "vitest";
import { bridgeUrlFrom, config } from "../src/config";

describe("bridgeUrlFrom", () => {
  it("uses the bridge on this computer by default", () => {
    expect(bridgeUrlFrom("")).toBe(config.defaultBridgeUrl);
    expect(config.defaultBridgeUrl).toBe("ws://127.0.0.1:8765");
  });

  it("takes another WebSocket address from ?bridge=", () => {
    expect(bridgeUrlFrom("?bridge=ws://127.0.0.1:8775")).toBe("ws://127.0.0.1:8775");
    expect(bridgeUrlFrom("?bridge=wss://bridge.example/telemetry")).toBe(
      "wss://bridge.example/telemetry",
    );
  });

  it("ignores anything that is not a WebSocket address", () => {
    for (const bad of [
      "?bridge=",
      "?bridge=http://127.0.0.1:8765",
      "?bridge=javascript:alert(1)",
      "?bridge=ws:",
    ]) {
      expect(bridgeUrlFrom(bad)).toBe(config.defaultBridgeUrl);
    }
  });
});
