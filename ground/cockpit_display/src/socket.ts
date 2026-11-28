// The connection to the bridge's WebSocket.
//
// A WebSocket is a connection that stays open, so the bridge can push a frame the moment it
// has one instead of the browser asking again and again. This client only listens: it never
// sends anything, and the bridge ignores anything a client sends anyway.
//
// When the connection closes (bridge stopped, restarted, or the network dropped) it opens a
// new one after a second, forever. If the connection stays open but frames stop coming, the
// watchdog closes it, which starts a fresh connection.

import type { SocketStatus } from "./model";

/** The part of the browser's WebSocket that this client uses. Tests pass a fake. */
export interface SocketLike {
  onopen: ((event: unknown) => void) | null;
  onclose: ((event: unknown) => void) | null;
  onerror: ((event: unknown) => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  close(): void;
}

export interface ClientEvents {
  status(status: SocketStatus): void;
  message(text: string): void;
}

export interface ClientOptions {
  /** Opens a socket. The default is the browser's WebSocket. */
  readonly open?: (url: string) => SocketLike;
  /** Seconds, monotonic. The default is performance.now(). */
  readonly now?: () => number;
  readonly reconnectDelayS: number;
  /** Close the connection when no message came for this long. */
  readonly deadAfterS: number;
}

export class BridgeClient {
  private socket: SocketLike | null = null;
  private retry: ReturnType<typeof setTimeout> | null = null;
  private lastMessageS = 0;
  private stopped = true;
  private readonly open: (url: string) => SocketLike;
  private readonly now: () => number;

  constructor(
    private readonly url: string,
    private readonly events: ClientEvents,
    private readonly options: ClientOptions,
  ) {
    this.open = options.open ?? ((target) => new WebSocket(target) as unknown as SocketLike);
    this.now = options.now ?? (() => performance.now() / 1000);
  }

  start(): void {
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.retry !== null) clearTimeout(this.retry);
    this.retry = null;
    const socket = this.socket;
    this.socket = null;
    if (socket !== null) {
      socket.onclose = null;
      socket.close();
    }
  }

  /** Call regularly, for example once per drawn frame. Closes a connection that went quiet. */
  watchdog(): void {
    if (this.socket !== null && this.now() - this.lastMessageS > this.options.deadAfterS) {
      this.socket.close(); // onclose follows and schedules a new connection
    }
  }

  private connect(): void {
    this.retry = null;
    if (this.stopped) return;
    this.events.status("connecting");
    let socket: SocketLike;
    try {
      socket = this.open(this.url);
    } catch {
      this.closed();
      return;
    }
    this.socket = socket;
    this.lastMessageS = this.now();
    socket.onopen = () => {
      this.lastMessageS = this.now();
      this.events.status("open");
    };
    socket.onmessage = (event) => {
      this.lastMessageS = this.now();
      if (typeof event.data === "string") this.events.message(event.data);
    };
    socket.onerror = () => {
      // The browser always follows an error with a close event, which reconnects.
    };
    socket.onclose = () => {
      if (this.socket === socket) this.socket = null;
      this.closed();
    };
  }

  private closed(): void {
    this.events.status("closed");
    if (this.stopped || this.retry !== null) return;
    this.retry = setTimeout(() => this.connect(), this.options.reconnectDelayS * 1000);
  }
}
