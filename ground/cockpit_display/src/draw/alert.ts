// The banner in the middle of the screen: LINK LOST, BRIDGE OFFLINE, NO DATA, or the
// neutral CONNECTING. A warning is red and breathes slowly, so it is hard to miss without
// flashing. While it shows, the rest of the HUD is greyed out by the model, because none
// of it is live.

import type { Layout } from "../layout";
import type { Alert } from "../model";
import { theme } from "../theme";
import { type Ctx, fitText, font, noShadow, roundedRect, softShadow, tracked } from "./canvas";

export function drawAlert(ctx: Ctx, layout: Layout, alert: Alert, timeS: number): void {
  const { u } = layout;
  const c = theme.color;
  const r = layout.alert;
  const lines = alert.detail.split("\n");
  const titleSize = theme.type.alertTitle[0] * u;
  const detailSize = theme.type.alertDetail[0] * u;
  const lineGap = detailSize * 1.45;
  const h = Math.max(r.h, titleSize * 2.2 + lineGap * lines.length);
  const y = layout.cy - h / 2;
  const radius = theme.size.radius.alert * u;

  roundedRect(ctx, r.x, y, r.w, h, radius);
  if (alert.level === "warning") {
    // A red glow that slowly swells and fades around a solid banner.
    const breathe = 0.5 + 0.5 * Math.sin(2 * Math.PI * theme.motion.alertPulseHz * timeS);
    ctx.shadowColor = c.warningGlow;
    ctx.shadowBlur = (2 + 4 * breathe) * u;
    ctx.fillStyle = c.warning;
    ctx.fill();
    noShadow(ctx);
  } else {
    softShadow(ctx, u, 3);
    ctx.fillStyle = c.panel;
    ctx.fill();
    noShadow(ctx);
    ctx.lineWidth = theme.size.line.hairline * u;
    ctx.strokeStyle = c.readoutEdge;
    ctx.stroke();
  }

  const titleBaseline = y + h / 2 - (lineGap * lines.length) / 2 + titleSize * 0.2;
  ctx.textBaseline = "alphabetic";
  font(ctx, theme.type.alertTitle, u);
  ctx.fillStyle = c.primary;
  tracked(ctx, alert.title, layout.cx, titleBaseline, "center", 0.06, titleSize);
  font(ctx, theme.type.alertDetail, u);
  ctx.fillStyle = alert.level === "warning" ? "rgba(255, 255, 255, 0.9)" : c.secondary;
  ctx.textAlign = "center";
  lines.forEach((line, i) => {
    const baseline = titleBaseline + detailSize * 1.9 + lineGap * i;
    ctx.fillText(fitText(ctx, line, r.w - 4 * u), layout.cx, baseline);
  });
}
