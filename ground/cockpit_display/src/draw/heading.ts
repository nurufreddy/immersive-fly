// The heading tape at the top: a compass scale that slides under a fixed readout box.
// The letters N, E, S and W mark north, east, south and west.

import { degrees, heading as headingText } from "../format";
import type { Layout } from "../layout";
import type { HudView } from "../model";
import { edgeFade, headingTicks } from "../scales";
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
} from "./canvas";

export function drawHeading(ctx: Ctx, layout: Layout, view: HudView): void {
  const r = layout.heading;
  const { u } = layout;
  if (r.w <= 0 || r.h <= 0) return;
  const s = theme.size;
  const c = theme.color;
  const radius = s.radius.glass * u;
  const live = view.heading.live;
  const value = view.heading.value;
  glass(ctx, r.x, r.y, r.w, r.h, radius, u);

  // A narrower tape shows fewer degrees, so the spacing between marks stays the same.
  const half = theme.scale.headingHalfRange * Math.min(r.w / (s.headingWidth * u), 1);
  const pxPerDeg = r.w / 2 / half;
  const middle = r.x + r.w / 2;
  const boxWidth = s.headingReadoutWidth * u;
  // A label that would touch the readout box is left out.
  const labelClear = boxWidth / 2 + 0.3 * u;
  if (value !== null) {
    ctx.save();
    roundedRect(ctx, r.x, r.y, r.w, r.h, radius);
    ctx.clip();
    font(ctx, theme.type.headingLabel, u);
    ctx.textBaseline = "middle";
    ctx.lineWidth = s.line.thin * u;
    const bottom = r.y + r.h;
    for (const tick of headingTicks(degrees(value), half)) {
      const alpha = 1 - edgeFade(tick.offset, half, 0.55);
      if (alpha <= 0.01) continue;
      const x = middle + tick.offset * pxPerDeg;
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = live ? (tick.major ? c.secondary : c.tertiary) : c.faint;
      ctx.beginPath();
      ctx.moveTo(x, bottom);
      ctx.lineTo(x, bottom - (tick.major ? 1.35 : 0.75) * u);
      ctx.stroke();
      const labelHalf = tick.label === null ? 0 : tabularWidth(ctx, tick.label) / 2;
      if (tick.label !== null && Math.abs(x - middle) - labelHalf > labelClear) {
        const cardinal = tick.value % 90 === 0;
        ctx.fillStyle = live ? (cardinal ? c.primary : c.secondary) : c.stale;
        tabular(ctx, tick.label, x, r.y + r.h * 0.42, "center");
      }
    }
    ctx.globalAlpha = 1;
    ctx.restore();
  }

  // The readout box in the middle shows the heading in whole degrees.
  const boxHeight = r.h + 1.2 * u;
  const boxX = middle - boxWidth / 2;
  const boxY = r.y - 0.6 * u;
  softShadow(ctx, u, 1.4);
  roundedRect(ctx, boxX, boxY, boxWidth, boxHeight, s.radius.readout * u);
  ctx.fillStyle = c.readout;
  ctx.fill();
  noShadow(ctx);
  ctx.lineWidth = s.line.hairline * u;
  ctx.strokeStyle = c.readoutEdge;
  ctx.stroke();

  const text = headingText(value);
  const size = font(ctx, theme.type.headingReadout, u);
  const degreeSign = value === null ? "" : "°";
  const numberWidth = tabularWidth(ctx, text);
  const signWidth = ctx.measureText(degreeSign).width;
  const start = middle - (numberWidth + signWidth) / 2;
  const baseline = r.y + r.h / 2 + size * 0.36;
  ctx.textBaseline = "alphabetic";
  ctx.fillStyle = live ? c.primary : c.stale;
  tabular(ctx, text, start, baseline, "left");
  ctx.fillStyle = live ? c.secondary : c.stale;
  ctx.textAlign = "left";
  ctx.fillText(degreeSign, start + numberWidth, baseline);
}
