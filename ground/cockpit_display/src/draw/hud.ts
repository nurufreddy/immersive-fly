// Draws the whole HUD for one screen refresh, back to front.

import type { Layout } from "../layout";
import type { HudView } from "../model";
import { theme } from "../theme";
import { drawAlert } from "./alert";
import type { Ctx } from "./canvas";
import { drawHeading } from "./heading";
import { drawAircraft, drawHorizon, drawRollScale, drawVignette } from "./horizon";
import { drawReplay } from "./replay";
import { drawFlightState, drawMode, drawStatusChips } from "./status";
import { drawTapes } from "./tapes";

export function drawHud(ctx: Ctx, layout: Layout, view: HudView, timeS: number): void {
  part(ctx, () => {
    ctx.fillStyle = theme.color.background;
    ctx.fillRect(0, 0, layout.width, layout.height);
  });
  part(ctx, () => drawHorizon(ctx, layout, view));
  part(ctx, () => drawVignette(ctx, layout));
  part(ctx, () => drawRollScale(ctx, layout, view));
  part(ctx, () => drawAircraft(ctx, layout));
  part(ctx, () => drawTapes(ctx, layout, view));
  part(ctx, () => drawHeading(ctx, layout, view));
  part(ctx, () => drawMode(ctx, layout, view));
  part(ctx, () => drawStatusChips(ctx, layout, view));
  part(ctx, () => drawFlightState(ctx, layout, view));
  const replay = view.replay;
  if (replay !== null) part(ctx, () => drawReplay(ctx, layout, replay));
  const alert = view.alert;
  if (alert !== null) part(ctx, () => drawAlert(ctx, layout, alert, timeS));
}

/** Each part starts from a clean drawing state and leaves none behind. */
function part(ctx: Ctx, draw: () => void): void {
  ctx.save();
  draw();
  ctx.restore();
}
