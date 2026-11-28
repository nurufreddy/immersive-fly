// The artificial horizon: sky and ground, the pitch ladder, the roll scale and the aircraft.
//
// The aircraft symbol stays fixed in the middle of the screen. The horizon moves around it,
// the way the real horizon looks from the cockpit: when the plane rolls right, the horizon
// turns the other way, and when the nose goes up, the horizon moves down.
// The roll scale is fixed at the top. The small triangle under it turns with the horizon and
// always points at the sky (a "sky pointer"), so it marks the bank angle on the scale.

import { degrees } from "../format";
import type { Layout } from "../layout";
import type { HudView } from "../model";
import { edgeFade, pitchRungs, ROLL_MARKS } from "../scales";
import { theme } from "../theme";
import { type Ctx, font, noShadow, softShadow, tabular } from "./canvas";

export function drawHorizon(ctx: Ctx, layout: Layout, view: HudView): void {
  const { width, height, cx, cy, u, pxPerDeg } = layout;
  const c = theme.color;
  const pitchDeg = degrees(view.pitch);
  const horizonY = pitchDeg * pxPerDeg; // canvas y grows downward, so nose up moves it down
  const extent = Math.hypot(width, height) + Math.abs(horizonY);
  const sky = view.attitudeLive ? c.sky : c.skyStale;
  const ground = view.attitudeLive ? c.ground : c.groundStale;
  const depth = height * 0.85;

  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(-view.roll);

  const skyFill = ctx.createLinearGradient(0, horizonY - depth, 0, horizonY);
  skyFill.addColorStop(0, sky[0]);
  skyFill.addColorStop(0.6, sky[1]);
  skyFill.addColorStop(1, sky[2]);
  ctx.fillStyle = skyFill;
  ctx.fillRect(-extent, horizonY - extent, 2 * extent, extent);

  const groundFill = ctx.createLinearGradient(0, horizonY, 0, horizonY + depth);
  groundFill.addColorStop(0, ground[0]);
  groundFill.addColorStop(0.4, ground[1]);
  groundFill.addColorStop(1, ground[2]);
  ctx.fillStyle = groundFill;
  ctx.fillRect(-extent, horizonY, 2 * extent, extent);

  ctx.shadowColor = view.attitudeLive ? c.horizonGlow : "transparent";
  ctx.shadowBlur = 1.4 * u;
  ctx.strokeStyle = view.attitudeLive ? c.horizonLine : c.stale;
  ctx.lineWidth = theme.size.line.regular * u;
  ctx.beginPath();
  ctx.moveTo(-extent, horizonY);
  ctx.lineTo(extent, horizonY);
  ctx.stroke();
  noShadow(ctx);

  drawLadder(ctx, layout, view, pitchDeg);
  drawSkyPointer(ctx, layout, view);
  ctx.restore();
}

/** Darkens the corners a little, which keeps the eye on the middle. */
export function drawVignette(ctx: Ctx, layout: Layout): void {
  const { width, height, cx, cy } = layout;
  const radius = Math.hypot(width, height) / 2;
  const fill = ctx.createRadialGradient(cx, cy, radius * 0.45, cx, cy, radius);
  fill.addColorStop(0, "rgba(0, 0, 0, 0)");
  fill.addColorStop(1, theme.color.vignette);
  ctx.fillStyle = fill;
  ctx.fillRect(0, 0, width, height);
}

function drawLadder(ctx: Ctx, layout: Layout, view: HudView, pitchDeg: number): void {
  const { u, pxPerDeg } = layout;
  const s = theme.size;
  const half = layout.ladderHalfRange;
  if (half <= 0 || layout.ladderRadius <= 0) return;
  const color = view.attitudeLive ? theme.color.primary : theme.color.stale;
  // Only inside the roll scale circle, so rungs never run into the scale or the tapes.
  ctx.save();
  ctx.beginPath();
  ctx.arc(0, 0, layout.ladderRadius, 0, 2 * Math.PI);
  ctx.clip();
  font(ctx, theme.type.ladderLabel, u);
  ctx.textBaseline = "middle";
  ctx.lineCap = "round";
  ctx.lineWidth = s.line.thin * u;
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  softShadow(ctx, u, 0.5);
  for (const rung of pitchRungs(pitchDeg, half)) {
    const alpha = 1 - edgeFade(rung.offset, half, 0.55);
    if (alpha <= 0.01) continue;
    const y = -rung.offset * pxPerDeg;
    const halfLength = (rung.major ? s.rungMajor : s.rungMinor) * u;
    ctx.globalAlpha = alpha * (rung.major ? 0.92 : 0.7);
    // Rungs below the horizon are dashed, as on aircraft displays.
    ctx.setLineDash(rung.value < 0 ? [1.1 * u, 0.8 * u] : []);
    ctx.beginPath();
    ctx.moveTo(-halfLength, y);
    ctx.lineTo(halfLength, y);
    ctx.stroke();
    if (rung.label !== null) {
      tabular(ctx, rung.label, -halfLength - 1.3 * u, y, "right");
      tabular(ctx, rung.label, halfLength + 1.3 * u, y, "left");
    }
  }
  ctx.setLineDash([]);
  ctx.globalAlpha = 1;
  noShadow(ctx);
  ctx.restore();
}

function drawSkyPointer(ctx: Ctx, layout: Layout, view: HudView): void {
  const { u, rollRadius } = layout;
  if (rollRadius <= 0) return;
  const tip = -rollRadius + 0.5 * u;
  const size = 1.5 * u;
  ctx.beginPath();
  ctx.moveTo(0, tip);
  ctx.lineTo(-size * 0.9, tip + size * 1.5);
  ctx.lineTo(size * 0.9, tip + size * 1.5);
  ctx.closePath();
  ctx.fillStyle = view.attitudeLive ? theme.color.primary : theme.color.stale;
  softShadow(ctx, u, 0.5);
  ctx.fill();
  noShadow(ctx);
}

/** The fixed roll scale: an arc with marks at 10, 20, 30, 45 and 60 degrees of bank. */
export function drawRollScale(ctx: Ctx, layout: Layout, view: HudView): void {
  const { cx, cy, u, rollRadius } = layout;
  if (rollRadius <= 0) return;
  const s = theme.size;
  const color = view.attitudeLive ? theme.color.secondary : theme.color.stale;
  ctx.save();
  ctx.translate(cx, cy);
  softShadow(ctx, u, 0.5);
  ctx.strokeStyle = color;
  ctx.lineWidth = s.line.thin * u;
  ctx.lineCap = "round";
  // Angles on a canvas start at 3 o'clock and turn clockwise. -90 degrees is 12 o'clock.
  const top = -Math.PI / 2;
  const sixty = Math.PI / 3;
  ctx.beginPath();
  ctx.arc(0, 0, rollRadius, top - sixty, top + sixty);
  ctx.stroke();
  for (const mark of ROLL_MARKS) {
    if (mark.deg === 0) continue;
    const angle = top + (mark.deg * Math.PI) / 180;
    const outer = rollRadius + (mark.long ? 2.1 : 1.2) * u;
    ctx.beginPath();
    ctx.moveTo(Math.cos(angle) * rollRadius, Math.sin(angle) * rollRadius);
    ctx.lineTo(Math.cos(angle) * outer, Math.sin(angle) * outer);
    ctx.stroke();
  }
  // Zero bank: a small triangle above the arc, pointing down at it.
  const base = -rollRadius - 2.4 * u;
  const size = 1.2 * u;
  ctx.beginPath();
  ctx.moveTo(0, -rollRadius - 0.6 * u);
  ctx.lineTo(-size, base);
  ctx.lineTo(size, base);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
  noShadow(ctx);
  ctx.restore();
}

/** The fixed aircraft symbol: two wings and a center dot. */
export function drawAircraft(ctx: Ctx, layout: Layout): void {
  const { cx, cy, u } = layout;
  const s = theme.size;
  const wing = s.wingLength * u;
  const gap = s.wingGap * u;
  const drop = 1.3 * u;
  const path = (): void => {
    ctx.beginPath();
    ctx.moveTo(-gap - wing, 0);
    ctx.lineTo(-gap, 0);
    ctx.lineTo(-gap, drop);
    ctx.moveTo(gap + wing, 0);
    ctx.lineTo(gap, 0);
    ctx.lineTo(gap, drop);
  };
  ctx.save();
  ctx.translate(cx, cy);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  // A dark outline first, then the white symbol on top, so it reads on sky and ground.
  path();
  ctx.strokeStyle = theme.color.aircraftEdge;
  ctx.lineWidth = (s.line.symbol + 0.24) * u * 2;
  ctx.stroke();
  path();
  ctx.strokeStyle = theme.color.aircraft;
  ctx.lineWidth = s.line.symbol * u * 2;
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(0, 0, 0.95 * u, 0, 2 * Math.PI);
  ctx.fillStyle = theme.color.aircraftEdge;
  ctx.fill();
  ctx.beginPath();
  ctx.arc(0, 0, 0.6 * u, 0, 2 * Math.PI);
  ctx.fillStyle = theme.color.aircraft;
  ctx.fill();
  ctx.restore();
}
