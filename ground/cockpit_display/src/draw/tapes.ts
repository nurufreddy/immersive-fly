// The airspeed tape (left) and the altitude tape (right). Each is a scale that scrolls
// behind a fixed readout box level with the aircraft symbol. Beside them are two thin bars:
// throttle next to airspeed, and climb rate next to altitude (up from the middle when
// climbing, down when descending).

import { oneDecimal, percent, readout, signed } from "../format";
import type { Layout, Rect } from "../layout";
import type { HudView, Reading } from "../model";
import { edgeFade, tapeTicks } from "../scales";
import { theme } from "../theme";
import {
  type Ctx,
  font,
  glass,
  noShadow,
  roundedRect,
  softShadow,
  tabular,
  tabularWidth,
  tracked,
  trackedWidth,
} from "./canvas";

type Side = "left" | "right";

interface TapeSpec {
  readonly rect: Rect;
  /** Which side of the screen the tape is on. Ticks face the middle. */
  readonly side: Side;
  readonly reading: Reading;
  readonly halfRange: number;
  readonly minorStep: number;
  readonly majorEvery: number;
  readonly min: number;
}

export function drawTapes(ctx: Ctx, layout: Layout, view: HudView): void {
  const sc = theme.scale;
  drawTape(ctx, layout, {
    rect: layout.speedTape,
    side: "left",
    reading: view.airspeed,
    halfRange: sc.speedHalfRange,
    minorStep: sc.speedMinorStep,
    majorEvery: sc.speedMajorEvery,
    min: 0,
  });
  drawTape(ctx, layout, {
    rect: layout.altitudeTape,
    side: "right",
    reading: view.altitude,
    halfRange: sc.altitudeHalfRange,
    minorStep: sc.altitudeMinorStep,
    majorEvery: sc.altitudeMajorEvery,
    min: Number.NEGATIVE_INFINITY,
  });
  drawCaption(ctx, layout, layout.speedCaption, "AIRSPEED", "m/s");
  drawCaption(ctx, layout, layout.altitudeCaption, "ALTITUDE", "m");
  drawThrottleBar(ctx, layout, view.throttle);
  drawClimbBar(ctx, layout, view.climb);
  drawInfo(ctx, layout, layout.speedInfo, [
    {
      caption: "GROUND",
      value: oneDecimal(view.groundspeed.value),
      unit: "m/s",
      live: view.groundspeed.live,
    },
    {
      caption: "THROTTLE",
      value: percent(view.throttle.value),
      unit: "",
      live: view.throttle.live,
    },
  ]);
  drawInfo(ctx, layout, layout.altitudeInfo, [
    { caption: "CLIMB", value: signed(view.climb.value), unit: "m/s", live: view.climb.live },
  ]);
}

function drawTape(ctx: Ctx, layout: Layout, spec: TapeSpec): void {
  const { u } = layout;
  const r = spec.rect;
  if (r.h <= 0) return;
  const s = theme.size;
  const c = theme.color;
  const radius = s.radius.glass * u;
  glass(ctx, r.x, r.y, r.w, r.h, radius, u);

  const value = spec.reading.value;
  const labelColor = spec.reading.live ? c.secondary : c.stale;
  const minorColor = spec.reading.live ? c.tertiary : c.faint;
  if (value !== null) {
    ctx.save();
    roundedRect(ctx, r.x, r.y, r.w, r.h, radius);
    ctx.clip();
    const pxPerUnit = r.h / (2 * spec.halfRange);
    const middle = r.y + r.h / 2;
    const edge = spec.side === "left" ? r.x + r.w : r.x; // the side facing the middle
    const away = spec.side === "left" ? -1 : 1;
    // Labels that would sit under the readout box are left out, so none peek out from it.
    const hidden = (s.readoutHeight / 2 + 0.9) * u;
    font(ctx, theme.type.tapeLabel, u);
    ctx.textBaseline = "middle";
    ctx.lineWidth = s.line.thin * u;
    ctx.lineCap = "butt";
    const ticks = tapeTicks(value, spec.halfRange, spec.minorStep, spec.majorEvery, spec.min);
    for (const tick of ticks) {
      const alpha = 1 - edgeFade(tick.offset, spec.halfRange);
      if (alpha <= 0.01) continue;
      const y = middle - tick.offset * pxPerUnit;
      const length = (tick.major ? s.tickMajor : s.tickMinor) * u;
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = tick.major ? labelColor : minorColor;
      ctx.beginPath();
      ctx.moveTo(edge, y);
      ctx.lineTo(edge + away * length, y);
      ctx.stroke();
      if (tick.label !== null && Math.abs(y - middle) > hidden) {
        ctx.fillStyle = labelColor;
        const x = edge + away * (s.tickMajor + 1) * u;
        tabular(ctx, tick.label, x, y, spec.side === "left" ? "right" : "left");
      }
    }
    ctx.globalAlpha = 1;
    ctx.restore();
  }
  drawReadout(ctx, layout, spec);
}

/** The box with the current value, level with the aircraft symbol. */
function drawReadout(ctx: Ctx, layout: Layout, spec: TapeSpec): void {
  const { u, cy } = layout;
  const s = theme.size;
  const c = theme.color;
  const r = spec.rect;
  const overhang = s.readoutOverhang * u;
  const h = s.readoutHeight * u;
  const x = r.x - overhang;
  const w = r.w + 2 * overhang;
  const y = cy - h / 2;

  // A small point on the side facing the aircraft symbol.
  const notch = 1.1 * u;
  const tipX = spec.side === "left" ? x + w + notch : x - notch;
  const baseX = spec.side === "left" ? x + w - 0.5 : x + 0.5;
  softShadow(ctx, u, 1.6);
  roundedRect(ctx, x, y, w, h, s.radius.readout * u);
  ctx.fillStyle = c.readout;
  ctx.fill();
  noShadow(ctx);
  ctx.beginPath();
  ctx.moveTo(baseX, cy - notch);
  ctx.lineTo(tipX, cy);
  ctx.lineTo(baseX, cy + notch);
  ctx.closePath();
  ctx.fill();
  roundedRect(ctx, x, y, w, h, s.radius.readout * u);
  ctx.lineWidth = s.line.hairline * u;
  ctx.strokeStyle = c.readoutEdge;
  ctx.stroke();

  const { whole, fraction } = readout(spec.reading.value);
  const live = spec.reading.live && spec.reading.value !== null;
  const wholeSize = font(ctx, theme.type.readout, u);
  const wholeWidth = tabularWidth(ctx, whole);
  font(ctx, theme.type.readoutFraction, u);
  const fractionWidth = tabularWidth(ctx, fraction);
  const start = x + w / 2 - (wholeWidth + fractionWidth) / 2;
  const baseline = cy + wholeSize * 0.36; // digits are about 0.72 em tall in Inter
  ctx.textBaseline = "alphabetic";
  ctx.fillStyle = live ? c.primary : c.stale;
  font(ctx, theme.type.readout, u);
  tabular(ctx, whole, start, baseline, "left");
  ctx.fillStyle = live ? c.secondary : c.stale;
  font(ctx, theme.type.readoutFraction, u);
  tabular(ctx, fraction, start + wholeWidth, baseline, "left");
}

function drawCaption(ctx: Ctx, layout: Layout, r: Rect, caption: string, unit: string): void {
  const { u } = layout;
  const c = theme.color;
  const size = font(ctx, theme.type.caption, u);
  ctx.textBaseline = "middle";
  const gap = 0.7 * u;
  const captionWidth = trackedWidth(ctx, caption, theme.captionTracking, size);
  const unitWidth = ctx.measureText(unit).width;
  const start = r.x + r.w / 2 - (captionWidth + gap + unitWidth) / 2;
  const y = r.y + r.h / 2;
  softShadow(ctx, u, 0.5);
  ctx.fillStyle = c.secondary;
  tracked(ctx, caption, start, y, "left", theme.captionTracking, size);
  ctx.fillStyle = c.tertiary;
  ctx.textAlign = "left";
  ctx.fillText(unit, start + captionWidth + gap, y);
  noShadow(ctx);
}

function drawThrottleBar(ctx: Ctx, layout: Layout, throttle: Reading): void {
  const r = layout.throttleBar;
  if (r.h <= 0) return;
  const c = theme.color;
  track(ctx, r);
  if (throttle.value === null) return;
  const fraction = Math.min(Math.max(throttle.value / 100, 0), 1);
  const h = r.h * fraction;
  if (h <= 0) return;
  roundedRect(ctx, r.x, r.y + r.h - h, r.w, h, r.w / 2);
  ctx.fillStyle = throttle.live ? c.secondary : c.stale;
  ctx.fill();
}

function drawClimbBar(ctx: Ctx, layout: Layout, climb: Reading): void {
  const r = layout.climbBar;
  if (r.h <= 0) return;
  const { u } = layout;
  const c = theme.color;
  track(ctx, r);
  const middle = r.y + r.h / 2;
  // A short mark at zero.
  ctx.fillStyle = c.tertiary;
  ctx.fillRect(r.x - 0.35 * u, middle - 0.06 * u, r.w + 0.7 * u, 0.12 * u);
  if (climb.value === null) return;
  const fraction = Math.min(Math.max(climb.value / theme.scale.climbRange, -1), 1);
  const h = (Math.abs(fraction) * r.h) / 2;
  if (h < 0.5) return;
  const y = fraction > 0 ? middle - h : middle;
  roundedRect(ctx, r.x, y, r.w, h, r.w / 2);
  ctx.fillStyle = climb.live ? c.primary : c.stale;
  ctx.fill();
}

function track(ctx: Ctx, r: Rect): void {
  roundedRect(ctx, r.x, r.y, r.w, r.h, r.w / 2);
  ctx.fillStyle = theme.color.faint;
  ctx.fill();
}

interface InfoLine {
  readonly caption: string;
  readonly value: string;
  readonly unit: string;
  readonly live: boolean;
}

/** Short lines under a tape: a caption, a value and its unit, centered. */
function drawInfo(ctx: Ctx, layout: Layout, r: Rect, lines: readonly InfoLine[]): void {
  const { u } = layout;
  const c = theme.color;
  const lineHeight = 2.7 * u;
  const gap = 0.8 * u;
  softShadow(ctx, u, 0.5);
  ctx.textBaseline = "middle";
  lines.forEach((line, i) => {
    const y = r.y + lineHeight * (i + 0.5);
    const captionSize = font(ctx, theme.type.caption, u);
    const captionWidth = trackedWidth(ctx, line.caption, theme.captionTracking, captionSize);
    font(ctx, theme.type.infoValue, u);
    const valueWidth = tabularWidth(ctx, line.value);
    font(ctx, theme.type.caption, u);
    const unitWidth = line.unit === "" ? 0 : ctx.measureText(line.unit).width + gap / 2;
    const total = captionWidth + gap + valueWidth + unitWidth;
    let x = r.x + r.w / 2 - total / 2;
    ctx.fillStyle = c.tertiary;
    tracked(ctx, line.caption, x, y, "left", theme.captionTracking, captionSize);
    x += captionWidth + gap;
    font(ctx, theme.type.infoValue, u);
    ctx.fillStyle = line.live ? c.primary : c.stale;
    tabular(ctx, line.value, x, y, "left");
    x += valueWidth + gap / 2;
    if (line.unit !== "") {
      font(ctx, theme.type.caption, u);
      ctx.fillStyle = c.tertiary;
      ctx.textAlign = "left";
      ctx.fillText(line.unit, x, y);
    }
  });
  noShadow(ctx);
}
