// Draws the whole HUD for one screen refresh, back to front.

import type { Layout } from "../layout";
import type { HudView } from "../model";
import { theme } from "../theme";
import { drawAlert } from "./alert";
import { drawCamera } from "./camera";
import type { Ctx } from "./canvas";
import { drawHeading } from "./heading";
import { drawAircraft, drawHorizon, drawRollScale, drawVignette } from "./horizon";
import { drawNotice } from "./notice";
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
  const camera = view.camera;
  if (camera !== null) part(ctx, () => drawCamera(ctx, layout, camera));
  part(ctx, () => drawFlightState(ctx, layout, view));
  const replay = view.replay;
  if (replay !== null) part(ctx, () => drawReplay(ctx, layout, replay));
  const notice = view.controlsAlert;
  if (notice !== null) {
    // Above REPLAY when both show, so neither hides the other.
    const r = layout.notice;
    const lift = replay === null ? 0 : layout.replay.h + 1.2 * layout.u;
    part(ctx, () => drawNotice(ctx, layout, { ...r, y: r.y - lift }, notice, timeS));
  }
  const alert = view.alert;
  if (alert !== null) part(ctx, () => drawAlert(ctx, layout, alert, timeS));
}

/** Each part starts from a clean drawing state and leaves none behind. */
function part(ctx: Ctx, draw: () => void): void {
  ctx.save();
  draw();
  ctx.restore();
}
