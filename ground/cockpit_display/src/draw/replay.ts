// The REPLAY capsule: shown while fly-replay plays a recorded flight, so nobody takes a
// recording for a live flight. Like a media player: when it was recorded, where the
// replay is, and a thin progress line along its bottom edge.

import { clock, recordedAt } from "../format";
import type { Layout } from "../layout";
import type { ReplayView } from "../model";
import { theme } from "../theme";
import {
  type Ctx,
  font,
  glass,
  roundedRect,
  tabular,
  tabularWidth,
  tracked,
  trackedWidth,
} from "./canvas";

const LABEL = "REPLAY";

export function drawReplay(ctx: Ctx, layout: Layout, replay: ReplayView): void {
  const r = layout.replay;
  const { u } = layout;
  const c = theme.color;
  const pad = 1.5 * u;
  const gap = 1.1 * u;
  const icon = 1.05 * u;

  const labelSize = font(ctx, theme.type.chip, u);
  const labelWidth = trackedWidth(ctx, LABEL, theme.captionTracking, labelSize);
  font(ctx, theme.type.replay, u);
  const time = `${clock(replay.positionS)} / ${clock(replay.durationS)}`;
  const timeWidth = tabularWidth(ctx, time);
  let recorded =
    replay.startUnixS === null ? replay.log : `Recorded ${recordedAt(replay.startUnixS)}`;
  let recordedWidth = ctx.measureText(recorded).width;

  const fixed = pad + icon + 0.8 * u + labelWidth + gap + timeWidth + pad;
  if (fixed + recordedWidth + gap > r.w) {
    recorded = ""; // not enough room: the label and the time matter more
    recordedWidth = 0;
  }
  const width = Math.min(fixed + (recorded === "" ? 0 : recordedWidth + gap), r.w);
  const x = r.x + r.w / 2 - width / 2;
  const mid = r.y + r.h / 2;
  const radius = r.h / 2;
  glass(ctx, x, r.y, width, r.h, radius, u);

  // A small play triangle, then REPLAY in the information color.
  let pen = x + pad;
  ctx.beginPath();
  ctx.moveTo(pen, mid - icon * 0.62);
  ctx.lineTo(pen + icon, mid);
  ctx.lineTo(pen, mid + icon * 0.62);
  ctx.closePath();
  ctx.fillStyle = c.info;
  ctx.fill();
  pen += icon + 0.8 * u;
  ctx.textBaseline = "middle";
  font(ctx, theme.type.chip, u);
  tracked(ctx, LABEL, pen, mid, "left", theme.captionTracking, labelSize);
  pen += labelWidth + gap;

  font(ctx, theme.type.replay, u);
  if (recorded !== "") {
    ctx.fillStyle = c.secondary;
    ctx.textAlign = "left";
    ctx.fillText(recorded, pen, mid);
    pen += recordedWidth + gap;
  }
  ctx.fillStyle = c.primary;
  tabular(ctx, time, pen, mid, "left");

  // Progress along the bottom edge, inside the rounded ends.
  const inset = radius;
  const lineWidth = width - 2 * inset;
  const lineY = r.y + r.h - 0.42 * u;
  const thickness = 0.2 * u;
  const progress =
    replay.durationS > 0 ? Math.min(Math.max(replay.positionS / replay.durationS, 0), 1) : 0;
  if (lineWidth > 0) {
    roundedRect(ctx, x + inset, lineY, lineWidth, thickness, thickness / 2);
    ctx.fillStyle = c.faint;
    ctx.fill();
    if (progress > 0) {
      roundedRect(ctx, x + inset, lineY, lineWidth * progress, thickness, thickness / 2);
      ctx.fillStyle = c.info;
      ctx.fill();
    }
  }
}
