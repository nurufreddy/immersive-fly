// Where everything goes, for a window of a given size in CSS pixels.
//
//   mode (top left)          heading tape             status chips (top right)
//                                                     camera direction
//
//        AIRSPEED                                          ALTITUDE
//   | |  speed tape  |     roll scale, horizon,     |  altitude tape  | |
//   | |   [readout]  |     aircraft symbol          |    [readout]    | |
//      throttle bar                                       climb bar
//          info                                              info
//
//                     CONTROLS LOST or REPLAY, when needed
//                          armed and flight state (bottom)
//
// In a narrow window the heading tape moves to a second row below mode and status.

import { theme } from "./theme";

export interface Rect {
  readonly x: number;
  readonly y: number;
  readonly w: number;
  readonly h: number;
}

export interface Layout {
  readonly width: number;
  readonly height: number;
  /** 1% of the shorter side, in CSS pixels. theme.ts sizes are in this unit. */
  readonly u: number;
  /** The aircraft symbol. The horizon turns around this point. */
  readonly cx: number;
  readonly cy: number;
  /** Pitch ladder scale: pixels per degree of pitch. */
  readonly pxPerDeg: number;
  readonly rollRadius: number;
  /** The pitch ladder is drawn inside this circle around the aircraft symbol. */
  readonly ladderRadius: number;
  /** Degrees of pitch ladder shown above and below the current pitch. */
  readonly ladderHalfRange: number;
  readonly mode: Rect;
  readonly status: Rect;
  /** Where the camera points, right aligned under the status chips. */
  readonly camera: Rect;
  readonly heading: Rect;
  readonly speedTape: Rect;
  readonly altitudeTape: Rect;
  readonly throttleBar: Rect;
  readonly climbBar: Rect;
  readonly speedCaption: Rect;
  readonly altitudeCaption: Rect;
  readonly speedInfo: Rect;
  readonly altitudeInfo: Rect;
  readonly bottom: Rect;
  /** The REPLAY capsule, above the bottom row, when a recording plays. */
  readonly replay: Rect;
  /** The CONTROLS LOST capsule, in the same place. It moves above REPLAY if both show. */
  readonly notice: Rect;
  readonly alert: Rect;
}

const MIN_SIDE_WIDTH = 38; // u, for the mode block and for the status chips
const MIN_HEADING_WIDTH = 36; // u, below this the heading tape moves to a second row
const TOP_HEIGHT = 9; // u, mode name and description
const BOTTOM_HEIGHT = 4.2; // u, the armed pill
const CAPTION_HEIGHT = 2.6; // u, above each tape
const INFO_HEIGHT = 5.4; // u, two lines below each tape
const INFO_WIDTH = 26; // u
const BAR_GAP = 1.3; // u, between a tape and its bar

export function computeLayout(width: number, height: number): Layout {
  const s = theme.size;
  const u = Math.min(width, height) / 100;
  const margin = s.margin * u;
  const cx = width / 2;

  // Top row: the heading tape in the middle, mode and status chips share the rest.
  const sideGap = 2 * u;
  let headingWidth = Math.min(
    s.headingWidth * u,
    width - 2 * margin - 2 * (MIN_SIDE_WIDTH * u + sideGap),
  );
  const twoRows = headingWidth < MIN_HEADING_WIDTH * u;
  let mode: Rect;
  let status: Rect;
  let heading: Rect;
  if (twoRows) {
    const half = width / 2 - margin - u;
    mode = rect(margin, margin, half, TOP_HEIGHT * u);
    status = rect(width - margin - half, margin, half, s.chipHeight * u);
    headingWidth = Math.min(s.headingWidth * u, width - 2 * margin);
    heading = rect(
      cx - headingWidth / 2,
      mode.y + mode.h + 1.5 * u,
      headingWidth,
      s.headingHeight * u,
    );
  } else {
    heading = rect(cx - headingWidth / 2, margin, headingWidth, s.headingHeight * u);
    const sideWidth = heading.x - sideGap - margin;
    mode = rect(margin, margin, sideWidth, TOP_HEIGHT * u);
    status = rect(heading.x + heading.w + sideGap, margin, sideWidth, s.chipHeight * u);
  }

  // The camera line sits under the chips, inside the height of the mode block.
  const camera = rect(status.x, status.y + status.h + 1.4 * u, status.w, s.cameraHeight * u);

  // Bottom row.
  const bottom = rect(
    margin,
    height - margin - BOTTOM_HEIGHT * u,
    width - 2 * margin,
    BOTTOM_HEIGHT * u,
  );

  // Tapes, between the rows, with the aircraft symbol level with their readouts.
  const top = Math.max(mode.y + mode.h, heading.y + heading.h) + 2 * u;
  const firstTapeTop = top + CAPTION_HEIGHT * u;
  const room = bottom.y - 1.5 * u - INFO_HEIGHT * u - firstTapeTop;
  const tapeHeight = Math.max(Math.min(s.tapeHeight * u, room), 0);
  // In a tall window the instruments move down to the middle of the free space.
  const tapeTop = firstTapeTop + Math.max(room - tapeHeight, 0) / 2;
  const tapeWidth = s.tapeWidth * u;
  const barSpace = (BAR_GAP + s.barWidth) * u;
  const overhang = s.readoutOverhang * u;
  const gap = Math.max(
    Math.min(s.tapeGap * u, cx - margin - tapeWidth - Math.max(barSpace, overhang)),
    0,
  );
  const cy = tapeTop + tapeHeight / 2;

  const speedTape = rect(cx - gap - tapeWidth, tapeTop, tapeWidth, tapeHeight);
  const altitudeTape = rect(cx + gap, tapeTop, tapeWidth, tapeHeight);
  const barHeight = tapeHeight * 0.82;
  const barY = cy - barHeight / 2;
  const throttleBar = rect(speedTape.x - barSpace, barY, s.barWidth * u, barHeight);
  const climbBar = rect(altitudeTape.x + tapeWidth + BAR_GAP * u, barY, s.barWidth * u, barHeight);

  const captionY = tapeTop - CAPTION_HEIGHT * u;
  const infoY = tapeTop + tapeHeight + 1.2 * u;
  const infoWidth = INFO_WIDTH * u;
  const speedCaption = rect(speedTape.x, captionY, tapeWidth, CAPTION_HEIGHT * u);
  const altitudeCaption = rect(altitudeTape.x, captionY, tapeWidth, CAPTION_HEIGHT * u);
  const speedInfo = centered(speedTape, infoWidth, infoY, INFO_HEIGHT * u, margin, width);
  const altitudeInfo = centered(altitudeTape, infoWidth, infoY, INFO_HEIGHT * u, margin, width);

  // The roll scale arc must stay clear of the tapes and the heading tape.
  const headingBottom = heading.y + heading.h;
  const rollRadius = Math.max(
    Math.min(s.rollRadius * u, (gap - 2 * u) / Math.sin(Math.PI / 3), cy - headingBottom - 5 * u),
    0,
  );

  // The pitch ladder stays inside the roll scale circle.
  const pxPerDeg = tapeHeight / theme.scale.pitchDegPerTapeHeight;
  const ladderRadius = Math.max(rollRadius - 2.2 * u, 0);
  const ladderHalfRange =
    pxPerDeg > 0
      ? Math.min(theme.scale.pitchHalfRange, Math.max((ladderRadius - 1.5 * u) / pxPerDeg, 0))
      : 0;

  const replayWidth = Math.min(s.replayWidth * u, width - 2 * margin);
  const replayHeight = s.replayHeight * u;
  const replay = rect(
    cx - replayWidth / 2,
    bottom.y - 1.6 * u - replayHeight,
    replayWidth,
    replayHeight,
  );

  const noticeHeight = s.noticeHeight * u;
  const notice = rect(replay.x, replay.y + replay.h - noticeHeight, replay.w, noticeHeight);

  const alertWidth = Math.min(s.alertWidth * u, width - 2 * margin);
  const alertHeight = s.alertHeight * u;
  const alert = rect(cx - alertWidth / 2, cy - alertHeight / 2, alertWidth, alertHeight);

  return {
    width,
    height,
    u,
    cx,
    cy,
    pxPerDeg,
    rollRadius,
    ladderRadius,
    ladderHalfRange,
    mode,
    status,
    camera,
    heading,
    speedTape,
    altitudeTape,
    throttleBar,
    climbBar,
    speedCaption,
    altitudeCaption,
    speedInfo,
    altitudeInfo,
    bottom,
    replay,
    notice,
    alert,
  };
}

function rect(x: number, y: number, w: number, h: number): Rect {
  return { x, y, w, h };
}

/** A box of width w centered under r, kept inside the margins. */
function centered(r: Rect, w: number, y: number, h: number, margin: number, width: number): Rect {
  const x = Math.min(Math.max(r.x + r.w / 2 - w / 2, margin), width - margin - w);
  return rect(x, y, w, h);
}
