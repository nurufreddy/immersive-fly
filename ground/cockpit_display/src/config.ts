// Behavior of the display: where the bridge is, and when data counts as old.
// The look (colors, fonts, sizes, motion) is in theme.ts.

export const config = {
  /** The bridge's WebSocket. Override it with ?bridge=ws://host:port in the page address. */
  defaultBridgeUrl: "ws://127.0.0.1:8765",
  /** Wait this long before connecting again after the bridge connection closes. */
  reconnectDelayS: 1,
  /** Before the first connection, show "Connecting" this long, then "Bridge offline". */
  connectingGraceS: 2,
  /** The bridge sends 20 frames per second. With no frame for this long, values turn grey. */
  feedStaleAfterS: 0.5,
  /** With no frame for this long, show NO DATA. */
  feedAlertAfterS: 1.5,
  /** With no frame for this long, close the connection and open a new one. */
  feedDeadAfterS: 3,
  /**
   * Battery colors in the status bar, from battery_remaining_percent. These are display
   * thresholds only. The aircraft's own battery failsafe is set in ArduPilot parameters.
   */
  battery: { lowPercent: 30, criticalPercent: 15 },
} as const;

/**
 * The bridge address from the page's query string, for example "?bridge=ws://127.0.0.1:8775".
 * Anything that is not a ws:// or wss:// address falls back to the default.
 */
export function bridgeUrlFrom(search: string): string {
  const requested = new URLSearchParams(search).get("bridge");
  if (requested === null) return config.defaultBridgeUrl;
  try {
    const url = new URL(requested);
    if ((url.protocol === "ws:" || url.protocol === "wss:") && url.hostname !== "") {
      return requested;
    }
  } catch {
    // Not a URL. Fall through to the default.
  }
  return config.defaultBridgeUrl;
}
