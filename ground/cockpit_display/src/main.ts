// Starts the cockpit display: connects to the bridge and redraws the HUD on every screen
// refresh.
//
// requestAnimationFrame asks the browser to call a function just before it paints the next
// frame, usually 60 times per second (more on fast screens). Drawing there gives smooth
// motion, and the browser pauses it in a hidden tab, so the display costs nothing there.
//
// devicePixelRatio is how many screen pixels make one CSS pixel: 2 on a Retina display.
// The canvas gets that many pixels, so lines and text stay sharp, and the drawing code
// keeps working in CSS pixels.

import { bridgeUrlFrom, config } from "./config";
import { clearTextCache } from "./draw/canvas";
import { drawHud } from "./draw/hud";
import { computeLayout, type Layout } from "./layout";
import { HudModel } from "./model";
import { BridgeClient } from "./socket";

const canvas = document.querySelector<HTMLCanvasElement>("#hud");
const ctx = canvas?.getContext("2d", { alpha: false }) ?? null;
if (canvas === null || ctx === null) {
  throw new Error("The cockpit display needs a <canvas id=hud> and a browser that can draw on it.");
}

const now = (): number => performance.now() / 1000;
const bridgeUrl = bridgeUrlFrom(window.location.search);
const model = new HudModel(bridgeUrl, now());

const client = new BridgeClient(
  bridgeUrl,
  {
    status: (status) => model.setStatus(status, now()),
    message: (text) => {
      if (!model.receive(text, now()) && model.invalidFrames === 1) {
        console.warn(`Ignoring a message from the bridge: ${model.lastError}`);
      }
    },
  },
  { reconnectDelayS: config.reconnectDelayS, deadAfterS: config.feedDeadAfterS },
);
client.start();

let layout: Layout | null = null;
let sizeKey = "";

function fitCanvas(target: HTMLCanvasElement, context: CanvasRenderingContext2D): Layout {
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const width = target.clientWidth;
  const height = target.clientHeight;
  const key = `${width}x${height}@${ratio}`;
  if (layout === null || key !== sizeKey) {
    sizeKey = key;
    target.width = Math.round(width * ratio);
    target.height = Math.round(height * ratio);
    layout = computeLayout(width, height);
  }
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  return layout;
}

function draw(): void {
  const t = now();
  client.watchdog();
  model.tick(t);
  if (canvas !== null && ctx !== null) drawHud(ctx, fitCanvas(canvas, ctx), model.view(t), t);
  requestAnimationFrame(draw);
}
requestAnimationFrame(draw);

// The HUD uses the Inter font, which the page bundles, so it works without internet. Until
// it has loaded, the system font stands in. Text widths are measured again after loading.
for (const weight of [500, 600, 700]) {
  document.fonts
    .load(`${weight} 16px "Inter Variable"`)
    .then(clearTextCache)
    .catch(() => {
      // The system font stays in use.
    });
}

// Full screen with F or a double click, for the cockpit monitor. Browsers without the
// standard full screen functions (older Safari) just stay in the window.
function toggleFullscreen(): void {
  const page = document.documentElement;
  if (!document.fullscreenElement) {
    if (typeof page.requestFullscreen === "function") page.requestFullscreen().catch(() => {});
  } else if (typeof document.exitFullscreen === "function") {
    document.exitFullscreen().catch(() => {});
  }
}
window.addEventListener("keydown", (event) => {
  if (event.key === "f" || event.key === "F") toggleFullscreen();
});
canvas.addEventListener("dblclick", toggleFullscreen);
