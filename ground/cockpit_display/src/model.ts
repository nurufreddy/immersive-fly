// The display's state: the newest frame, the smoothed values, and what to warn about.
// main.ts feeds it messages and the time. view() turns it into what the HUD draws, so the
// drawing code makes no decisions of its own and the logic is easy to test.

import { config } from "./config";
import * as format from "./format";
import { Smoother, wrapTwoPi } from "./smoothing";
import {
  type Field,
  FRAME_VERSION,
  type InputStatus,
  parseFrame,
  type Source,
  type TelemetryFrame,
} from "./telemetry";
import { theme } from "./theme";

export type SocketStatus = "connecting" | "open" | "closed";

/** A value to draw. live is false when it stopped updating: draw it grey. */
export interface Reading {
  readonly value: number | null;
  readonly live: boolean;
}

export type BatteryLevel = "ok" | "low" | "critical" | "unknown";

export interface Alert {
  /** info is neutral (connecting), warning is red. */
  readonly level: "info" | "warning";
  readonly title: string;
  readonly detail: string;
}

/** A recording being played by fly-replay. */
export interface ReplayView {
  readonly log: string;
  /** When the recording started, from the log name. null for other names. */
  readonly startUnixS: number | null;
  readonly positionS: number;
  readonly durationS: number;
}

/** The cockpit sticks (M6) or the head tracker (M7), SITL only. */
export interface InputView {
  /** active: in use. lost: it stopped (sticks: the radio has control; head: the camera
   * is centered). */
  readonly state: "active" | "lost";
  /** false when the frames stopped coming: draw it grey. */
  readonly live: boolean;
}

/** Where the camera gimbal points (M7). */
export interface CameraView {
  /** Radians, smoothed. Left or right of the nose, positive right, -pi to pi. */
  readonly yaw: number;
  /** Radians, smoothed. Up or down from the horizon, positive up. */
  readonly pitch: number;
  /** false: the gimbal stopped reporting, so draw it grey. */
  readonly live: boolean;
}

export interface HudView {
  /** Radians, smoothed. 0 (level) when unknown. */
  readonly roll: number;
  readonly pitch: number;
  /** false: the attitude is stale or unknown, so the horizon is drawn without color. */
  readonly attitudeLive: boolean;
  /** Radians, 0 up to 2 pi. */
  readonly heading: Reading;
  readonly airspeed: Reading;
  readonly groundspeed: Reading;
  readonly altitude: Reading;
  readonly climb: Reading;
  readonly throttle: Reading;
  readonly batteryVoltage: Reading;
  readonly batteryPercent: Reading;
  readonly batteryLevel: BatteryLevel;
  readonly mode: string | null;
  readonly modeDetail: string | null;
  readonly modeLive: boolean;
  readonly armed: boolean | null;
  readonly armedLive: boolean;
  readonly vtol: string | null;
  readonly landed: string | null;
  readonly stateLive: boolean;
  readonly source: Source | null;
  readonly linkOk: boolean;
  readonly alert: Alert | null;
  /** Set when the frames come from a recording. The HUD then says REPLAY. */
  readonly replay: ReplayView | null;
  /** null when fly-controls is off, or the bridge has no cockpit controls. */
  readonly controls: InputView | null;
  /** null when no head tracker runs, or the bridge has no head tracking. */
  readonly head: InputView | null;
  /** null when the vehicle has no camera gimbal, or has not said where it points. */
  readonly camera: CameraView | null;
  /**
   * CONTROLS LOST, shown below the horizon and not in the middle: the instruments are still
   * live and the pilot needs them. null while the alert in the middle shows, because that
   * one says nothing on screen is live.
   */
  readonly controlsAlert: Alert | null;
}

export class HudModel {
  private status: SocketStatus = "connecting";
  private openedAtS: number | null = null;
  private frame: TelemetryFrame | null = null;
  private frameAtS = 0;
  private wrongVersion: number | null = null;
  private lastTickS: number;
  private readonly startedAtS: number;

  private readonly roll = new Smoother(theme.motion.attitudeSmoothS, "pi");
  private readonly pitch = new Smoother(theme.motion.attitudeSmoothS, "pi");
  private readonly heading = new Smoother(theme.motion.headingSmoothS, "twoPi");
  private readonly airspeed = new Smoother(theme.motion.tapeSmoothS);
  private readonly groundspeed = new Smoother(theme.motion.tapeSmoothS);
  private readonly altitude = new Smoother(theme.motion.tapeSmoothS);
  private readonly climb = new Smoother(theme.motion.tapeSmoothS);
  private readonly throttle = new Smoother(theme.motion.tapeSmoothS);
  private readonly cameraYaw = new Smoother(theme.motion.cameraSmoothS, "pi");
  private readonly cameraPitch = new Smoother(theme.motion.cameraSmoothS, "pi");

  /** Messages that were not usable frames, and the reason for the last one. */
  invalidFrames = 0;
  lastError: string | null = null;

  constructor(
    readonly bridgeUrl: string,
    nowS: number,
  ) {
    this.startedAtS = nowS;
    this.lastTickS = nowS;
  }

  setStatus(status: SocketStatus, nowS: number): void {
    this.status = status;
    this.openedAtS = status === "open" ? nowS : null;
  }

  /** Handle one message from the bridge. Returns false when it was not a usable frame. */
  receive(text: string, nowS: number): boolean {
    const result = parseFrame(text);
    if (result.ok) {
      this.frame = result.frame;
      this.frameAtS = nowS;
      this.wrongVersion = null;
      return true;
    }
    if (result.version !== null) this.wrongVersion = result.version;
    this.invalidFrames += 1;
    this.lastError = result.error;
    return false;
  }

  /** Move the smoothed values toward the newest frame. Call once per drawn frame. */
  tick(nowS: number): void {
    const dt = nowS - this.lastTickS;
    this.lastTickS = nowS;
    const f = this.frame?.fields;
    if (f === undefined) return;
    this.roll.update(f.roll_rad.value, dt);
    this.pitch.update(f.pitch_rad.value, dt);
    this.heading.update(headingField(this.frame)?.value ?? null, dt);
    this.airspeed.update(f.airspeed_m_s.value, dt);
    this.groundspeed.update(f.groundspeed_m_s.value, dt);
    this.altitude.update(f.altitude_rel_m.value, dt);
    this.climb.update(f.climb_rate_m_s.value, dt);
    this.throttle.update(f.throttle_percent.value, dt);
    this.cameraYaw.update(f.gimbal_yaw_rad.value, dt);
    this.cameraPitch.update(f.gimbal_pitch_rad.value, dt);
  }

  view(nowS: number): HudView {
    const frame = this.frame;
    const f = frame?.fields;
    const fresh = frame !== null && nowS - this.frameAtS < config.feedStaleAfterS;
    const live = (field: Field<unknown> | undefined): boolean =>
      fresh && field !== undefined && !field.stale && field.value !== null;
    const reading = (smoother: Smoother, field: Field<unknown> | undefined): Reading => ({
      value: smoother.value,
      live: live(field),
    });

    const percent = f?.battery_remaining_percent.value ?? null;
    const mode = f?.flight_mode.value ?? null;
    const alert = this.alert(nowS);
    return {
      roll: this.roll.value ?? 0,
      pitch: this.pitch.value ?? 0,
      attitudeLive: live(f?.roll_rad) && live(f?.pitch_rad),
      heading: reading(this.heading, headingField(frame)),
      airspeed: reading(this.airspeed, f?.airspeed_m_s),
      groundspeed: reading(this.groundspeed, f?.groundspeed_m_s),
      altitude: reading(this.altitude, f?.altitude_rel_m),
      climb: reading(this.climb, f?.climb_rate_m_s),
      throttle: reading(this.throttle, f?.throttle_percent),
      batteryVoltage: {
        value: f?.battery_voltage_v.value ?? null,
        live: live(f?.battery_voltage_v),
      },
      batteryPercent: { value: percent, live: live(f?.battery_remaining_percent) },
      batteryLevel: batteryLevel(percent),
      mode,
      modeDetail: format.modeDescription(mode),
      modeLive: live(f?.flight_mode),
      armed: f?.armed.value ?? null,
      armedLive: live(f?.armed),
      vtol: format.vtolText(f?.vtol_state.value ?? null),
      landed: format.landedText(f?.landed_state.value ?? null),
      stateLive: live(f?.vtol_state) && live(f?.landed_state),
      source: frame?.source ?? null,
      linkOk: alert === null && fresh && frame !== null && !frame.link.lost,
      alert,
      replay: replayView(frame),
      controls: inputView(frame?.controls, fresh),
      head: inputView(frame?.head, fresh),
      camera: this.cameraView(f, live),
      controlsAlert: alert === null ? controlsAlert(frame) : null,
    };
  }

  private cameraView(
    f: TelemetryFrame["fields"] | undefined,
    live: (field: Field<unknown> | undefined) => boolean,
  ): CameraView | null {
    const yaw = this.cameraYaw.value;
    const pitch = this.cameraPitch.value;
    if (f === undefined || yaw === null || pitch === null) return null;
    if (f.gimbal_yaw_rad.value === null || f.gimbal_pitch_rad.value === null) return null;
    return { yaw, pitch, live: live(f.gimbal_yaw_rad) && live(f.gimbal_pitch_rad) };
  }

  private alert(nowS: number): Alert | null {
    const url = this.bridgeUrl;
    if (this.wrongVersion !== null) {
      return warning(
        "UPDATE NEEDED",
        `The bridge sends telemetry version ${this.wrongVersion}. This display reads version ${FRAME_VERSION}.\nUpdate the older of the two.`,
      );
    }
    const frame = this.frame;
    if (frame === null) {
      if (this.status === "open" && this.openedAtS !== null) {
        const waited = nowS - this.openedAtS;
        if (waited < config.feedAlertAfterS) return info("CONNECTING", `Connected to ${url}`);
        return warning(
          "NO DATA",
          `The bridge at ${url} has sent nothing for ${format.duration(waited)}.`,
        );
      }
      if (nowS - this.startedAtS < config.connectingGraceS) {
        return info("CONNECTING", `Looking for the bridge at ${url}`);
      }
      return warning(
        "BRIDGE OFFLINE",
        `Can't reach the bridge at ${url}.\nIs it running? Retrying every second.`,
      );
    }
    if (this.status !== "open") {
      return warning(
        "BRIDGE OFFLINE",
        `Lost the connection to the bridge at ${url}.\nRetrying every second.`,
      );
    }
    const age = nowS - this.frameAtS;
    if (age >= config.feedAlertAfterS) {
      return warning("NO DATA", `The bridge has sent nothing for ${format.duration(age)}.`);
    }
    const vehicle = frame.source === "sitl" ? "simulator" : "aircraft";
    if (!frame.link.connected) {
      const heartbeatAge = frame.link.heartbeat_age_s;
      const last =
        heartbeatAge === null ? "" : `\nLast heartbeat ${format.duration(heartbeatAge + age)} ago.`;
      return warning("LINK LOST", `The bridge has no connection to the ${vehicle}.${last}`);
    }
    if (frame.link.lost) {
      const heartbeatAge = frame.link.heartbeat_age_s;
      return warning(
        "LINK LOST",
        heartbeatAge === null
          ? `No heartbeat from the ${vehicle} yet.`
          : `No heartbeat from the ${vehicle} for ${format.duration(heartbeatAge + age)}.`,
      );
    }
    return null;
  }
}

/**
 * The heading to draw. ATTITUDE.yaw arrives 20 times per second with decimals, VFR_HUD.heading
 * 10 times per second in whole degrees. ArduPilot fills both from the same attitude estimate,
 * so yaw is used when it is there, for smoother motion, and heading otherwise.
 */
function headingField(frame: TelemetryFrame | null): Field<number> | undefined {
  if (frame === null) return undefined;
  const yaw = frame.fields.yaw_rad;
  if (yaw.value !== null) return { value: wrapTwoPi(yaw.value), stale: yaw.stale };
  return frame.fields.heading_rad;
}

function replayView(frame: TelemetryFrame | null): ReplayView | null {
  const replay = frame?.replay;
  if (replay === undefined) return null;
  return {
    log: replay.log,
    startUnixS: format.logStartUnixS(replay.log),
    positionS: replay.position_s,
    durationS: replay.duration_s,
  };
}

function inputView(input: InputStatus | undefined, fresh: boolean): InputView | null {
  if (input === undefined || input.state === "off") return null;
  return { state: input.state, live: fresh };
}

function controlsAlert(frame: TelemetryFrame | null): Alert | null {
  const controls = frame?.controls;
  if (controls?.state !== "lost") return null;
  return warning("CONTROLS LOST", controls.detail ?? "No stick input.");
}

function batteryLevel(percent: number | null): BatteryLevel {
  if (percent === null) return "unknown";
  if (percent <= config.battery.criticalPercent) return "critical";
  if (percent <= config.battery.lowPercent) return "low";
  return "ok";
}

function warning(title: string, detail: string): Alert {
  return { level: "warning", title, detail };
}

function info(title: string, detail: string): Alert {
  return { level: "info", title, detail };
}
