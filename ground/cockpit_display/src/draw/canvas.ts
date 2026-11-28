// Drawing helpers shared by the HUD parts: fonts, tabular numbers, rounded shapes.
//
// The HUD is drawn on an HTML canvas: a drawing surface painted with code (lines, fills,
// text), cleared and redrawn on every screen refresh. The canvas works in CSS pixels here;
// main.ts scales it for sharp drawing on high resolution (Retina) screens.

import { type TypeStyle, theme } from "../theme";

export type Ctx = CanvasRenderingContext2D;
export type Align = "left" | "center" | "right";

/** Set the font from a theme type style and the layout unit. */
export function font(ctx: Ctx, style: TypeStyle, u: number): number {
  const size = style[0] * u;
  ctx.font = `${style[1]} ${size.toFixed(2)}px ${theme.font.family}`;
  return size;
}

// Widths of the widest digit, per font. Cleared when the web font finishes loading.
const digitWidths = new Map<string, number>();

export function clearTextCache(): void {
  digitWidths.clear();
}

function digitWidth(ctx: Ctx): number {
  let width = digitWidths.get(ctx.font);
  if (width === undefined) {
    width = 0;
    for (const digit of "0123456789") width = Math.max(width, ctx.measureText(digit).width);
    digitWidths.set(ctx.font, width);
  }
  return width;
}

function isDigit(char: string): boolean {
  return char >= "0" && char <= "9";
}

/**
 * Width of text with tabular digits: every digit takes the width of the widest one, so a
 * changing number does not shift left and right. Other characters keep their own width.
 */
export function tabularWidth(ctx: Ctx, text: string): number {
  const digit = digitWidth(ctx);
  let width = 0;
  for (const char of text) width += isDigit(char) ? digit : ctx.measureText(char).width;
  return width;
}

/** Draw text with tabular digits, aligned at x. The current textBaseline sets y. */
export function tabular(ctx: Ctx, text: string, x: number, y: number, align: Align): number {
  const digit = digitWidth(ctx);
  const width = tabularWidth(ctx, text);
  let pen = align === "left" ? x : align === "right" ? x - width : x - width / 2;
  const saved = ctx.textAlign;
  ctx.textAlign = "center";
  for (const char of text) {
    const advance = isDigit(char) ? digit : ctx.measureText(char).width;
    ctx.fillText(char, pen + advance / 2, y);
    pen += advance;
  }
  ctx.textAlign = saved;
  return width;
}

/** Small capitals with extra letter spacing, for captions such as AIRSPEED. */
export function tracked(
  ctx: Ctx,
  text: string,
  x: number,
  y: number,
  align: Align,
  trackingEm: number,
  sizePx: number,
): number {
  const gap = trackingEm * sizePx;
  const chars = [...text];
  const widths = chars.map((char) => ctx.measureText(char).width);
  const width = widths.reduce((sum, w) => sum + w, 0) + gap * Math.max(chars.length - 1, 0);
  let pen = align === "left" ? x : align === "right" ? x - width : x - width / 2;
  const saved = ctx.textAlign;
  ctx.textAlign = "left";
  chars.forEach((char, i) => {
    ctx.fillText(char, pen, y);
    pen += (widths[i] ?? 0) + gap;
  });
  ctx.textAlign = saved;
  return width;
}

export function trackedWidth(ctx: Ctx, text: string, trackingEm: number, sizePx: number): number {
  const chars = [...text];
  const sum = chars.reduce((total, char) => total + ctx.measureText(char).width, 0);
  return sum + trackingEm * sizePx * Math.max(chars.length - 1, 0);
}

/** Shorten text with an ellipsis until it fits in maxWidth. */
export function fitText(ctx: Ctx, text: string, maxWidth: number): string {
  if (ctx.measureText(text).width <= maxWidth) return text;
  let end = text.length;
  while (end > 0 && ctx.measureText(`${text.slice(0, end)}…`).width > maxWidth) end -= 1;
  return end === 0 ? "" : `${text.slice(0, end).trimEnd()}…`;
}

/** A rounded rectangle path. Works in every browser, unlike ctx.roundRect in older ones. */
export function roundedRect(ctx: Ctx, x: number, y: number, w: number, h: number, r: number): void {
  const radius = Math.max(Math.min(r, w / 2, h / 2), 0);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

/** A glass panel: a dark see-through fill with a faint edge. */
export function glass(
  ctx: Ctx,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
  u: number,
  fill: string = theme.color.glass,
): void {
  roundedRect(ctx, x, y, w, h, r);
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.lineWidth = theme.size.line.hairline * u;
  ctx.strokeStyle = theme.color.glassEdge;
  ctx.stroke();
}

/** Soft dark shadow under text and symbols, so they read on bright sky and dark ground. */
export function softShadow(ctx: Ctx, u: number, blurU = 0.6): void {
  ctx.shadowColor = theme.color.shadow;
  ctx.shadowBlur = blurU * u;
  ctx.shadowOffsetX = 0;
  ctx.shadowOffsetY = 0.08 * u;
}

export function noShadow(ctx: Ctx): void {
  ctx.shadowColor = "transparent";
  ctx.shadowBlur = 0;
  ctx.shadowOffsetX = 0;
  ctx.shadowOffsetY = 0;
}
