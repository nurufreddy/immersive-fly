// The look of the HUD in one place: colors, type, sizes, scales and motion.
// Change values here to restyle the display. Nothing else needs to change.
//
// Sizes are in u: 1 u is 1% of the shorter side of the window, so the HUD keeps its
// proportions on any screen. A 1440 x 900 window has u = 9 px.
//
// Color has a meaning, so it is used sparingly:
//   white      instruments and values
//   grey       values that stopped updating (stale), or an instrument with no data
//   green      on: motors armed (like a switch), link ok, sticks and head tracking in use
//   amber      caution: battery low
//   red        warning: link lost, no bridge, battery critical, sticks or head tracking lost
//   cyan       information: connected to the simulator, playing a recording, where the
//              camera points

export const theme = {
  font: {
    family: '"Inter Variable", Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
  },

  color: {
    background: "#05070b",

    // Artificial horizon: a deep sky that brightens toward the horizon, and warm earth.
    sky: ["#06204a", "#1554a3", "#3d8be0"],
    ground: ["#6e4b2e", "#43301e", "#1a120b"],
    // The same, without color, for an attitude that is stale or unknown.
    skyStale: ["#15181d", "#262b33", "#3a4049"],
    groundStale: ["#3a3632", "#25221f", "#121110"],
    horizonLine: "rgba(255, 255, 255, 0.92)",
    horizonGlow: "rgba(190, 225, 255, 0.55)",
    vignette: "rgba(0, 0, 0, 0.42)",

    primary: "rgba(255, 255, 255, 0.97)",
    secondary: "rgba(235, 242, 255, 0.66)",
    tertiary: "rgba(235, 242, 255, 0.40)",
    faint: "rgba(235, 242, 255, 0.16)",
    stale: "rgba(235, 242, 255, 0.34)",
    shadow: "rgba(0, 0, 0, 0.45)",

    // Glass panels behind the tapes and chips, and the solid readout boxes.
    glass: "rgba(10, 14, 22, 0.28)",
    glassEdge: "rgba(255, 255, 255, 0.10)",
    readout: "rgba(5, 8, 13, 0.86)",
    readoutEdge: "rgba(255, 255, 255, 0.20)",
    panel: "#0b0f16",

    aircraft: "#ffffff",
    aircraftEdge: "rgba(0, 0, 0, 0.6)",

    ok: "#30d158",
    okText: "#04210d",
    caution: "#ff9f0a",
    warning: "#ff453a",
    warningGlow: "rgba(255, 69, 58, 0.55)",
    info: "#64d2ff",
  },

  // [size in u, weight]. Weights are multiples of 100, which every browser's canvas accepts.
  // Numbers are drawn with tabular (fixed width) digits, so they do not jitter.
  type: {
    readout: [5.4, 600],
    readoutFraction: [3.4, 600],
    tapeLabel: [2.05, 500],
    caption: [1.32, 600],
    infoValue: [1.85, 500],
    modeName: [3.9, 700],
    modeDetail: [1.85, 500],
    headingReadout: [2.6, 600],
    headingLabel: [1.7, 500],
    ladderLabel: [1.55, 500],
    chip: [1.45, 600],
    status: [1.75, 500],
    alertTitle: [4.2, 700],
    alertDetail: [1.95, 500],
    replay: [1.55, 500],
    notice: [1.6, 500],
    camera: [1.6, 500],
  },
  /** Extra space between letters of the small capital captions, in em. */
  captionTracking: 0.14,

  size: {
    margin: 4,
    tapeWidth: 12,
    tapeHeight: 58,
    tapeGap: 40, // from the center of the screen to the inner edge of each tape
    readoutHeight: 7.6,
    readoutOverhang: 1.2, // how far the readout box reaches past the tape on each side
    tickMinor: 1.25,
    tickMajor: 2.2,
    headingWidth: 54,
    headingHeight: 5.6,
    headingReadoutWidth: 9.6,
    rollRadius: 30,
    wingLength: 10,
    wingGap: 4.2,
    rungMajor: 7.5,
    rungMinor: 3.6,
    barWidth: 0.6, // throttle and climb bars beside the tapes
    chipHeight: 3.6,
    alertWidth: 62,
    alertHeight: 15,
    replayWidth: 64,
    replayHeight: 3.6,
    noticeHeight: 4.2, // CONTROLS LOST, above the bottom row
    cameraHeight: 2.6, // where the camera points, under the status chips
    radius: { glass: 1.5, readout: 1.2, chip: 1.8, alert: 2.6 },
    line: { hairline: 0.12, thin: 0.2, regular: 0.3, symbol: 0.32 },
  },

  scale: {
    speedHalfRange: 10, // m/s shown above and below the pointer
    speedMinorStep: 1,
    speedMajorEvery: 5,
    altitudeHalfRange: 20, // m
    altitudeMinorStep: 1,
    altitudeMajorEvery: 5,
    climbRange: 5, // m/s at the end of the climb bar
    headingHalfRange: 30, // degrees
    pitchHalfRange: 22, // degrees of pitch ladder shown
    pitchDegPerTapeHeight: 40, // degrees of pitch across the height of a tape
  },

  motion: {
    attitudeSmoothS: 0.06,
    headingSmoothS: 0.09,
    tapeSmoothS: 0.12,
    cameraSmoothS: 0.1,
    alertPulseHz: 0.75,
  },
} as const;

export type Theme = typeof theme;
export type TypeStyle = readonly [size: number, weight: number];
