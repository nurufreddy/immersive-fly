import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SocketStatus } from "../src/model";
import { BridgeClient, type SocketLike } from "../src/socket";

class FakeSocket implements SocketLike {
  onopen: ((event: unknown) => void) | null = null;
  onclose: ((event: unknown) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  closed = false;

  constructor(readonly url: string) {}

  close(): void {
    this.closed = true;
  }
  // Test controls, as the browser would do them.
  open(): void {
    this.onopen?.({});
  }
  receive(data: unknown): void {
    this.onmessage?.({ data });
  }
  drop(): void {
    this.onerror?.({});
    this.onclose?.({});
  }
}

let sockets: FakeSocket[];
let statuses: SocketStatus[];
let messages: string[];
let clock: number;

function makeClient(): BridgeClient {
  return new BridgeClient(
    "ws://127.0.0.1:8765",
    { status: (s) => statuses.push(s), message: (m) => messages.push(m) },
    {
      open: (url) => {
        const socket = new FakeSocket(url);
        sockets.push(socket);
        return socket;
      },
      now: () => clock,
      reconnectDelayS: 1,
      deadAfterS: 3,
    },
  );
}

beforeEach(() => {
  vi.useFakeTimers();
  sockets = [];
  statuses = [];
  messages = [];
  clock = 0;
});

afterEach(() => {
  vi.useRealTimers();
});

describe("BridgeClient", () => {
  it("connects and passes on text messages", () => {
    const client = makeClient();
    client.start();
    expect(sockets[0]?.url).toBe("ws://127.0.0.1:8765");
    sockets[0]?.open();
    sockets[0]?.receive('{"type":"telemetry"}');
    sockets[0]?.receive(new ArrayBuffer(4)); // binary messages are not frames
    expect(statuses).toEqual(["connecting", "open"]);
    expect(messages).toEqual(['{"type":"telemetry"}']);
  });

  it("connects again one second after the connection closes", () => {
    const client = makeClient();
    client.start();
    sockets[0]?.open();
    sockets[0]?.drop();
    expect(statuses.at(-1)).toBe("closed");
    vi.advanceTimersByTime(999);
    expect(sockets).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(2);
    expect(statuses.at(-1)).toBe("connecting");
  });

  it("keeps trying when the bridge is not there", () => {
    const client = makeClient();
    client.start();
    for (let i = 0; i < 5; i++) {
      sockets.at(-1)?.drop();
      vi.advanceTimersByTime(1000);
    }
    expect(sockets).toHaveLength(6);
  });

  it("closes a connection that went quiet, which starts a new one", () => {
    const client = makeClient();
    client.start();
    sockets[0]?.open();
    clock = 2;
    sockets[0]?.receive("x");
    clock = 4.9;
    client.watchdog();
    expect(sockets[0]?.closed).toBe(false);
    clock = 5.1;
    client.watchdog();
    expect(sockets[0]?.closed).toBe(true);
  });

  it("stops for good", () => {
    const client = makeClient();
    client.start();
    sockets[0]?.open();
    client.stop();
    expect(sockets[0]?.closed).toBe(true);
    vi.advanceTimersByTime(5000);
    expect(sockets).toHaveLength(1);
  });

  it("retries when the browser refuses to open the socket", () => {
    let attempts = 0;
    const client = new BridgeClient(
      "ws://127.0.0.1:8765",
      { status: (s) => statuses.push(s), message: () => {} },
      {
        open: () => {
          attempts += 1;
          throw new Error("refused");
        },
        now: () => clock,
        reconnectDelayS: 1,
        deadAfterS: 3,
      },
    );
    client.start();
    expect(statuses).toEqual(["connecting", "closed"]);
    vi.advanceTimersByTime(1000);
    expect(attempts).toBe(2);
    client.stop();
  });
});
