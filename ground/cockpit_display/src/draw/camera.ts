// Where the camera points (M7), right aligned under the status chips: a small dial with
// the nose at the top and a cyan wedge toward where the camera looks, then CAMERA and the
// angles in words. Only drawn when the vehicle reports a camera gimbal.

import { cameraText } from "../format";
import type { Layout } from "../layout";
import type { CameraView } from "../model";
import { theme } from "../theme";
import { type Ctx, fitText, font, noShadow, softShadow, tracked, trackedWidth } from "./canvas";

const CAPTION = "CAMERA";
const WEDGE_HALF = (24 * Math.PI) / 180; // half the width of the view wedge

export function drawCamera(ctx: Ctx, layout: Layout, camera: CameraView): void {
  const r = layout.camera;
  const { u } = layout;
  if (r.w <= 0 || r.h <= 0) return;
  const c = theme.color;
  const mid = r.y + r.h / 2;
  const radius = r.h * 0.4;
  const gap = 0.9 * u;

  const captionSize = font(ctx, theme.type.chip, u);
  let captionWidth = trackedWidth(ctx, CAPTION, theme.captionTracking, captionSize) + gap;
  font(ctx, theme.type.camera, u);
  let text = cameraText(camera.yaw, camera.pitch);
  let textWidth = ctx.measureText(text).width;
  const dialWidth = 2 * radius + gap;
  if (dialWidth + captionWidth + textWidth > r.w) captionWidth = 0; // the words matter more
  if (dialWidth + captionWidth + textWidth > r.w) {
    text = fitText(ctx, text, Math.max(r.w - dialWidth, 0));
    textWidth = ctx.measureText(text).width;
  }
  let x = r.x + r.w - (dialWidth + captionWidth + textWidth);

  // The dial: the plane's nose is at the top, the wedge turns the way the camera looks.
  const centerX = x + radius;
  softShadow(ctx, u, 0.6);
  ctx.beginPath();
  ctx.arc(centerX, mid, radius, 0, 2 * Math.PI);
  ctx.lineWidth = theme.size.line.thin * u;
  ctx.strokeStyle = camera.live ? c.secondary : c.stale;
  ctx.stroke();
  // Canvas angles start at 3 o'clock and turn clockwise, so the nose is -90 degrees and
  // a camera turned right (positive yaw) turns the wedge clockwise.
  const toward = -Math.PI / 2 + camera.yaw;
  ctx.beginPath();
  ctx.moveTo(centerX, mid);
  ctx.arc(centerX, mid, radius * 0.86, toward - WEDGE_HALF, toward + WEDGE_HALF);
  ctx.closePath();
  ctx.fillStyle = camera.live ? c.info : c.stale;
  ctx.fill();
  x += dialWidth;

  ctx.textBaseline = "middle";
  if (captionWidth > 0) {
    font(ctx, theme.type.chip, u);
    ctx.fillStyle = camera.live ? c.tertiary : c.stale;
    tracked(ctx, CAPTION, x, mid, "left", theme.captionTracking, captionSize);
    x += captionWidth;
  }
  font(ctx, theme.type.camera, u);
  ctx.fillStyle = camera.live ? c.secondary : c.stale;
  ctx.textAlign = "left";
  ctx.fillText(text, x, mid);
  noShadow(ctx);
}
