// CONTROLS LOST: a red capsule above the bottom row, while the HUD stays live. The cockpit
// sticks stopped flying the simulator (a device was unplugged, or fly-controls went
// silent), so control went back to the radio. It breathes like the alert in the middle,
// but stays clear of the horizon and the tapes, because the pilot still needs them.

import type { Layout, Rect } from "../layout";
import type { Alert } from "../model";
import { theme } from "../theme";
import { type Ctx, fitText, font, noShadow, roundedRect, tracked, trackedWidth } from "./canvas";

export function drawNotice(ctx: Ctx, layout: Layout, r: Rect, notice: Alert, timeS: number): void {
  const { u } = layout;
  const c = theme.color;
  const pad = 1.8 * u;
  const gap = 1.2 * u;
  const mid = r.y + r.h / 2;

  const titleSize = font(ctx, theme.type.chip, u);
  const titleWidth = trackedWidth(ctx, notice.title, theme.captionTracking, titleSize);
  font(ctx, theme.type.notice, u);
  const room = r.w - 2 * pad - titleWidth - gap;
  const detail = room > 4 * u ? fitText(ctx, notice.detail.replace(/\n/gu, " "), room) : "";
  const detailWidth = detail === "" ? 0 : ctx.measureText(detail).width;
  const width = Math.min(2 * pad + titleWidth + (detail === "" ? 0 : gap + detailWidth), r.w);
  const x = r.x + r.w / 2 - width / 2;

  const breathe = 0.5 + 0.5 * Math.sin(2 * Math.PI * theme.motion.alertPulseHz * timeS);
  roundedRect(ctx, x, r.y, width, r.h, r.h / 2);
  ctx.shadowColor = c.warningGlow;
  ctx.shadowBlur = (1.5 + 3 * breathe) * u;
  ctx.fillStyle = c.warning;
  ctx.fill();
  noShadow(ctx);

  ctx.textBaseline = "middle";
  font(ctx, theme.type.chip, u);
  ctx.fillStyle = c.primary;
  tracked(ctx, notice.title, x + pad, mid, "left", theme.captionTracking, titleSize);
  if (detail !== "") {
    font(ctx, theme.type.notice, u);
    ctx.fillStyle = "rgba(255, 255, 255, 0.9)";
    ctx.textAlign = "left";
    ctx.fillText(detail, x + pad + titleWidth + gap, mid);
  }
}
