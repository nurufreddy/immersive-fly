// Status around the edges: the flight mode (top left), the simulator, link and battery
// chips (top right), and at the bottom who flies the aircraft (armed, the cockpit sticks)
// with what it is doing.

import { oneDecimal, UNKNOWN } from "../format";
import type { Layout } from "../layout";
import type { HudView } from "../model";
import { theme } from "../theme";
import {
  type Ctx,
  fitText,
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

/** Top left: the flight mode in large type, and what it does in plain words. */
export function drawMode(ctx: Ctx, layout: Layout, view: HudView): void {
  const r = layout.mode;
  const { u } = layout;
  const c = theme.color;
  softShadow(ctx, u, 0.8);
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  const nameSize = font(ctx, theme.type.modeName, u);
  const nameBaseline = r.y + nameSize * 0.82;
  ctx.fillStyle = view.modeLive ? c.primary : c.stale;
  ctx.fillText(fitText(ctx, view.mode ?? UNKNOWN, r.w), r.x, nameBaseline);
  if (view.modeDetail !== null) {
    const detailSize = font(ctx, theme.type.modeDetail, u);
    ctx.fillStyle = view.modeLive ? c.secondary : c.stale;
    ctx.fillText(fitText(ctx, view.modeDetail, r.w), r.x, nameBaseline + detailSize * 1.55);
  }
  noShadow(ctx);
}

interface Chip {
  readonly width: number;
  draw(x: number): void;
}

/** Top right: chips for the simulator, the link and the battery, right aligned. */
export function drawStatusChips(ctx: Ctx, layout: Layout, view: HudView): void {
  const r = layout.status;
  const { u } = layout;
  const gap = 1.1 * u;
  // From the right edge inward. When space runs out, the leftmost chips are left out.
  const chips = [batteryChip(ctx, layout, view), linkChip(ctx, layout, view)];
  if (view.source === "sitl") chips.push(textChip(ctx, layout, "SIMULATOR", theme.color.info));
  let x = r.x + r.w;
  for (const chip of chips) {
    if (x - chip.width < r.x) break;
    x -= chip.width;
    chip.draw(x);
    x -= gap;
  }
}

function chipFrame(
  ctx: Ctx,
  layout: Layout,
  x: number,
  w: number,
): { y: number; h: number; mid: number } {
  const { u } = layout;
  const r = layout.status;
  const h = theme.size.chipHeight * u;
  glass(ctx, x, r.y, w, h, theme.size.radius.chip * u, u);
  return { y: r.y, h, mid: r.y + h / 2 };
}

function textChip(ctx: Ctx, layout: Layout, text: string, color: string): Chip {
  const { u } = layout;
  const size = font(ctx, theme.type.chip, u);
  const pad = 1.4 * u;
  const width = trackedWidth(ctx, text, theme.captionTracking, size) + 2 * pad;
  return {
    width,
    draw: (x) => {
      const { mid } = chipFrame(ctx, layout, x, width);
      const chipSize = font(ctx, theme.type.chip, u);
      ctx.textBaseline = "middle";
      ctx.fillStyle = color;
      tracked(ctx, text, x + pad, mid, "left", theme.captionTracking, chipSize);
    },
  };
}

function linkChip(ctx: Ctx, layout: Layout, view: HudView): Chip {
  const { u } = layout;
  const c = theme.color;
  const size = font(ctx, theme.type.chip, u);
  const pad = 1.3 * u;
  const dot = 0.55 * u;
  const label = "LINK";
  const width =
    pad + 2 * dot + 0.9 * u + trackedWidth(ctx, label, theme.captionTracking, size) + pad;
  return {
    width,
    draw: (x) => {
      const { mid } = chipFrame(ctx, layout, x, width);
      ctx.beginPath();
      ctx.arc(x + pad + dot, mid, dot, 0, 2 * Math.PI);
      ctx.fillStyle = view.linkOk ? c.ok : c.warning;
      ctx.fill();
      const chipSize = font(ctx, theme.type.chip, u);
      ctx.textBaseline = "middle";
      ctx.fillStyle = view.linkOk ? c.secondary : c.warning;
      tracked(
        ctx,
        label,
        x + pad + 2 * dot + 0.9 * u,
        mid,
        "left",
        theme.captionTracking,
        chipSize,
      );
    },
  };
}

function batteryChip(ctx: Ctx, layout: Layout, view: HudView): Chip {
  const { u } = layout;
  const c = theme.color;
  const pad = 1.3 * u;
  const iconWidth = 3.3 * u;
  const iconHeight = 1.6 * u;
  const known = view.batteryPercent.value !== null || view.batteryVoltage.value !== null;
  const percentText =
    view.batteryPercent.value === null ? null : `${Math.round(view.batteryPercent.value)}%`;
  const voltageText =
    view.batteryVoltage.value === null ? null : `${oneDecimal(view.batteryVoltage.value)} V`;
  const main = percentText ?? voltageText ?? "No data";
  const extra = percentText !== null ? voltageText : null;
  font(ctx, theme.type.chip, u);
  const mainWidth = tabularWidth(ctx, main);
  font(ctx, theme.type.status, u);
  const extraWidth = extra === null ? 0 : 0.8 * u + tabularWidth(ctx, extra);
  const width = pad + iconWidth + 1 * u + mainWidth + extraWidth + pad;
  const live = view.batteryPercent.live || view.batteryVoltage.live;
  const levelColor =
    view.batteryLevel === "critical"
      ? c.warning
      : view.batteryLevel === "low"
        ? c.caution
        : c.primary;
  return {
    width,
    draw: (x) => {
      const { mid } = chipFrame(ctx, layout, x, width);
      // Battery outline with a fill for the charge left, like a phone's status bar.
      const ix = x + pad;
      const iy = mid - iconHeight / 2;
      const body = iconWidth - 0.35 * u;
      roundedRect(ctx, ix, iy, body, iconHeight, 0.4 * u);
      ctx.lineWidth = theme.size.line.thin * u;
      ctx.strokeStyle = known && live ? c.secondary : c.stale;
      ctx.stroke();
      ctx.fillStyle = known && live ? c.secondary : c.stale;
      ctx.fillRect(ix + body + 0.08 * u, mid - 0.35 * u, 0.22 * u, 0.7 * u);
      if (view.batteryPercent.value !== null) {
        const inset = 0.28 * u;
        const fraction = Math.min(Math.max(view.batteryPercent.value / 100, 0), 1);
        const fillWidth = (body - 2 * inset) * fraction;
        if (fillWidth > 0) {
          roundedRect(ctx, ix + inset, iy + inset, fillWidth, iconHeight - 2 * inset, 0.2 * u);
          ctx.fillStyle = live ? levelColor : c.stale;
          ctx.fill();
        }
      }
      const tx = ix + iconWidth + 1 * u;
      ctx.textBaseline = "middle";
      font(ctx, theme.type.chip, u);
      ctx.fillStyle = !known ? c.tertiary : live ? levelColor : c.stale;
      if (known) {
        tabular(ctx, main, tx, mid, "left");
      } else {
        ctx.textAlign = "left";
        ctx.fillText(main, tx, mid);
      }
      if (extra !== null) {
        font(ctx, theme.type.status, u);
        ctx.fillStyle = live ? c.secondary : c.stale;
        tabular(ctx, extra, tx + mainWidth + 0.8 * u, mid, "left");
      }
    },
  };
}

/**
 * Bottom center: ARMED or DISARMED, then a pill for each input the bridge passes on:
 * STICKS while fly-controls runs, HEAD while a head tracker runs (green dot: in use, red:
 * it stopped). Then the VTOL and landed state.
 */
export function drawFlightState(ctx: Ctx, layout: Layout, view: HudView): void {
  const r = layout.bottom;
  const { u } = layout;
  const c = theme.color;
  const h = r.h;
  const mid = r.y + h / 2;

  const label = view.armed === null ? UNKNOWN : view.armed ? "ARMED" : "DISARMED";
  const pillSize = font(ctx, theme.type.chip, u);
  const pad = 1.6 * u;
  const pillWidth = trackedWidth(ctx, label, theme.captionTracking, pillSize) + 2 * pad;
  const dot = 0.55 * u;
  const inputs = [
    { label: "STICKS", input: view.controls },
    { label: "HEAD", input: view.head },
  ].flatMap(({ label, input }) =>
    input === null
      ? []
      : [
          {
            label,
            input,
            width:
              pad +
              2 * dot +
              0.9 * u +
              trackedWidth(ctx, label, theme.captionTracking, pillSize) +
              pad,
          },
        ],
  );
  const inputsSpace = inputs.reduce((sum, pill) => sum + pill.width + 1 * u, 0);
  const details = [view.vtol, view.landed].filter((text): text is string => text !== null);
  const detailText = details.join("  ·  ");
  font(ctx, theme.type.status, u);
  const detailWidth = detailText === "" ? 0 : ctx.measureText(detailText).width + 1.6 * u;
  const total = Math.min(pillWidth + inputsSpace + detailWidth, r.w);
  let x = r.x + r.w / 2 - total / 2;

  // Armed means the motors can spin. Green, like a switch that is on.
  const armedLive = view.armedLive && view.armed !== null;
  roundedRect(ctx, x, r.y, pillWidth, h, h / 2);
  if (view.armed === true && armedLive) {
    softShadow(ctx, u, 1.2);
    ctx.fillStyle = c.ok;
    ctx.fill();
    noShadow(ctx);
  } else {
    glass(ctx, x, r.y, pillWidth, h, h / 2, u);
  }
  font(ctx, theme.type.chip, u);
  ctx.textBaseline = "middle";
  ctx.fillStyle = view.armed === true && armedLive ? c.okText : armedLive ? c.secondary : c.stale;
  tracked(ctx, label, x + pad, mid, "left", theme.captionTracking, pillSize);
  x += pillWidth;

  for (const { label: name, input, width } of inputs) {
    x += 1 * u;
    const ok = input.state === "active";
    glass(ctx, x, r.y, width, h, h / 2, u);
    ctx.beginPath();
    ctx.arc(x + pad + dot, mid, dot, 0, 2 * Math.PI);
    ctx.fillStyle = !input.live ? c.stale : ok ? c.ok : c.warning;
    ctx.fill();
    font(ctx, theme.type.chip, u);
    ctx.textBaseline = "middle";
    ctx.fillStyle = !input.live ? c.stale : ok ? c.secondary : c.warning;
    tracked(ctx, name, x + pad + 2 * dot + 0.9 * u, mid, "left", theme.captionTracking, pillSize);
    x += width;
  }
  x += 1.6 * u;

  if (detailText !== "") {
    font(ctx, theme.type.status, u);
    softShadow(ctx, u, 0.6);
    ctx.fillStyle = view.stateLive ? c.secondary : c.stale;
    ctx.textAlign = "left";
    ctx.fillText(fitText(ctx, detailText, r.x + r.w - x), x, mid);
    noShadow(ctx);
  }
}
