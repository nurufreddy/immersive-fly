// The HUD's colors, the same as the cockpit display (ground/cockpit_display/src/theme.ts).
// Color has a meaning, so it is used sparingly:
//   white   instruments and values
//   grey    values that stopped updating (stale), or an instrument with no data
//   green   on: motors armed, link ok, sticks and head tracking in use
//   amber   caution: battery low
//   red     warning: link lost, no bridge, battery critical, sticks or head tracking lost
//   cyan    information: connected to the simulator, playing a recording, where the camera points

using UnityEngine;

namespace ImmersiveFly.Vr.App
{
    public static class Palette
    {
        public static readonly Color Background = Rgb(0x05070b);
        public static readonly Color Panel = new Color(5 / 255f, 8 / 255f, 13 / 255f, 0.86f);
        public static readonly Color PanelEdge = new Color(1f, 1f, 1f, 0.20f);
        public static readonly Color Primary = new Color(1f, 1f, 1f, 0.97f);
        public static readonly Color Secondary = new Color(235 / 255f, 242 / 255f, 1f, 0.66f);
        public static readonly Color Stale = new Color(235 / 255f, 242 / 255f, 1f, 0.34f);
        public static readonly Color Ok = Rgb(0x30d158);
        public static readonly Color Caution = Rgb(0xff9f0a);
        public static readonly Color Warning = Rgb(0xff453a);
        public static readonly Color Info = Rgb(0x64d2ff);

        // The attitude indicator: sky and earth, and the same without color when stale.
        public static readonly Color Sky = Rgb(0x1554a3);
        public static readonly Color Ground = Rgb(0x6e4b2e);
        public static readonly Color SkyStale = Rgb(0x262b33);
        public static readonly Color GroundStale = Rgb(0x3a3632);

        // The stand-in camera's world.
        public static readonly Color StandInSky = Rgb(0x7fb2e5);
        public static readonly Color StandInGround = Rgb(0x4d5a3a);
        public static readonly Color StandInGridMinor = Rgb(0x66734f);
        public static readonly Color StandInGridMajor = Rgb(0xb5bf9c);

        public static Color Live(bool live)
        {
            return live ? Primary : Stale;
        }

        private static Color Rgb(int rgb)
        {
            return new Color(((rgb >> 16) & 255) / 255f, ((rgb >> 8) & 255) / 255f, (rgb & 255) / 255f, 1f);
        }
    }
}
