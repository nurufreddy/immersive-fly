// Text for the HUD, by the same rules as the cockpit display
// (ground/cockpit_display/src/format.ts), so both show a value the same way. Values arrive in
// SI units (radians, m, m/s) and become display text here.
//
// Every number is written with InvariantCulture: a German Quest would otherwise show 12,4.

using System;
using System.Collections.Generic;
using System.Globalization;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>A readout split into a large whole part and a smaller decimal part: 12.4 is
    /// "12" and ".4".</summary>
    public readonly struct Readout
    {
        public readonly string Whole;
        public readonly string Fraction;

        public Readout(string whole, string fraction)
        {
            Whole = whole;
            Fraction = fraction;
        }
    }

    public static class Format
    {
        /// <summary>Shown in place of a number that is unknown.</summary>
        public const string Unknown = "--";

        private static readonly CultureInfo Invariant = CultureInfo.InvariantCulture;

        public static double Degrees(double radians)
        {
            return radians * 180 / Math.PI;
        }

        /// <summary>Rounds like JavaScript's Math.round: halves go up (2.5 is 3, -2.5 is -2).
        /// Math.Round would round halves to even, and the two displays would disagree.</summary>
        public static double RoundHalfUp(double value)
        {
            return Math.Floor(value + 0.5);
        }

        /// <summary>A number with a fixed count of decimals, without the "-0.0" that rounding
        /// can make.</summary>
        public static string Fixed(double value, int decimals)
        {
            var pattern = "F" + decimals.ToString(Invariant);
            var text = value.ToString(pattern, Invariant);
            return double.Parse(text, Invariant) == 0 ? 0.0.ToString(pattern, Invariant) : text;
        }

        /// <summary>Speed and altitude readouts: one decimal, none from 1000 up (there is no
        /// room).</summary>
        public static Readout Readout(double? value)
        {
            if (value == null)
            {
                return new Readout(Unknown, string.Empty);
            }
            if (Math.Abs(value.Value) >= 999.95)
            {
                return new Readout(Fixed(value.Value, 0), string.Empty);
            }
            var text = Fixed(value.Value, 1);
            var dot = text.IndexOf('.');
            return new Readout(text.Substring(0, dot), text.Substring(dot));
        }

        /// <summary>A climb rate with its sign: "+0.4", "-1.2", "0.0".</summary>
        public static string Signed(double? value, int decimals = 1)
        {
            if (value == null)
            {
                return Unknown;
            }
            var text = Fixed(value.Value, decimals);
            return double.Parse(text, Invariant) > 0 ? "+" + text : text;
        }

        /// <summary>One decimal, or Unknown.</summary>
        public static string OneDecimal(double? value)
        {
            return value == null ? Unknown : Fixed(value.Value, 1);
        }

        /// <summary>Heading in whole degrees with three digits, like a compass: "005",
        /// "356".</summary>
        public static string Heading(double? radians)
        {
            if (radians == null)
            {
                return Unknown;
            }
            var degrees = RoundHalfUp(Degrees(radians.Value)) % 360;
            if (degrees < 0)
            {
                degrees += 360;
            }
            return ((long)degrees).ToString("000", Invariant);
        }

        public static string Percent(double? value)
        {
            return value == null ? Unknown : ((long)RoundHalfUp(value.Value)).ToString(Invariant) + "%";
        }

        /// <summary>Seconds for a short wait: "0.8 s", "3.4 s", "12 s", "2 min".</summary>
        public static string Duration(double seconds)
        {
            if (seconds < 9.95)
            {
                return Fixed(seconds, 1) + " s";
            }
            if (seconds < 119.5)
            {
                return ((long)RoundHalfUp(seconds)).ToString(Invariant) + " s";
            }
            return ((long)Math.Floor(seconds / 60)).ToString(Invariant) + " min";
        }

        /// <summary>A position in a recording, like a media player: "1:23", "12:05",
        /// "1:02:03".</summary>
        public static string Clock(double seconds)
        {
            var whole = (long)Math.Max(Math.Floor(seconds), 0);
            var hours = whole / 3600;
            var minutes = whole % 3600 / 60;
            var secs = (whole % 60).ToString("00", Invariant);
            return hours > 0
                ? hours.ToString(Invariant) + ":" + minutes.ToString("00", Invariant) + ":" + secs
                : minutes.ToString(Invariant) + ":" + secs;
        }

        /// <summary>
        /// What each ArduPlane flight mode does, in a few words. Names are pymavlink's. The
        /// same list as the cockpit display, checked against the ArduPilot Plane docs
        /// (ardupilot.org/plane/docs/flight-modes.html). A mode that is not listed shows its
        /// name only.
        /// </summary>
        public static readonly IReadOnlyDictionary<string, string> ModeDescriptions = new Dictionary<string, string>
        {
            ["MANUAL"] = "No stabilization",
            ["CIRCLE"] = "Circling, holds altitude",
            ["STABILIZE"] = "Levels when the sticks are released",
            ["TRAINING"] = "Roll and pitch are limited",
            ["ACRO"] = "Sticks set the rotation rate",
            ["FBWA"] = "Holds the roll and pitch you set",
            ["FBWB"] = "Holds altitude, throttle sets speed",
            ["CRUISE"] = "Holds altitude and track",
            ["AUTOTUNE"] = "Tuning roll and pitch control",
            ["AUTO"] = "Flying the mission",
            ["RTL"] = "Flying home to circle there",
            ["LOITER"] = "Circling the loiter point",
            ["TAKEOFF"] = "Climbing out to takeoff altitude",
            ["GUIDED"] = "Flying to a point it was sent to",
            ["INITIALISING"] = "Starting up",
            ["QSTABILIZE"] = "Hover, levels itself",
            ["QHOVER"] = "Hover, holds altitude",
            ["QLOITER"] = "Hover, holds position",
            ["QLAND"] = "Landing straight down",
            ["QRTL"] = "Returning home to land",
            ["QAUTOTUNE"] = "Tuning hover control",
            ["QACRO"] = "Hover, sticks set the rotation rate",
            ["THERMAL"] = "Circling to find rising air",
            ["LOITERALTQLAND"] = "Descending, then landing vertically",
        };

        public static string ModeDescription(string mode)
        {
            return mode != null && ModeDescriptions.TryGetValue(mode, out var text) ? text : null;
        }

        public static string VtolText(string state)
        {
            switch (state)
            {
                case "multicopter":
                    return "Multicopter";
                case "fixed_wing":
                    return "Fixed wing";
                case "transition_to_fixed_wing":
                    return "Transition to fixed wing";
                case "transition_to_multicopter":
                    return "Transition to multicopter";
                default:
                    return null;
            }
        }

        public static string LandedText(string state)
        {
            switch (state)
            {
                case "on_ground":
                    return "On ground";
                case "in_air":
                    return "In air";
                case "takeoff":
                    return "Taking off";
                case "landing":
                    return "Landing";
                default:
                    return null;
            }
        }

        /// <summary>Where the camera points, in words, from yaw (positive right) and pitch
        /// (positive up) in radians: "35° right  ·  20° down", "10° left", or "Straight
        /// ahead" within half a degree.</summary>
        public static string CameraText(double yawRad, double pitchRad)
        {
            var yaw = (long)RoundHalfUp(Degrees(yawRad));
            var pitch = (long)RoundHalfUp(Degrees(pitchRad));
            var parts = new List<string>(2);
            if (yaw != 0)
            {
                parts.Add(Math.Abs(yaw).ToString(Invariant) + "° " + (yaw > 0 ? "right" : "left"));
            }
            if (pitch != 0)
            {
                parts.Add(Math.Abs(pitch).ToString(Invariant) + "° " + (pitch > 0 ? "up" : "down"));
            }
            return parts.Count == 0 ? "Straight ahead" : string.Join("  ·  ", parts);
        }
    }
}
