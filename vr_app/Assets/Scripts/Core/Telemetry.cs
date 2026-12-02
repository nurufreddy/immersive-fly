// Telemetry frames from the bridge (ground/bridge), version 1, for the HUD in the headset.
// interfaces/telemetry.schema.json is the contract. The rules match the cockpit display's
// reader (ground/cockpit_display/src/telemetry.ts):
//
// - A frame without a required part, or with a wrong type, is refused, like the schema.
// - The reader is a little more lenient than the schema, so a small bridge change does not
//   blank the HUD: unknown keys are ignored, an unknown vtol_state or landed_state becomes
//   "undefined", and numbers are not range checked.

using System;
using System.IO;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>A number, or null when unknown. Stale when it stopped updating.</summary>
    public readonly struct NumberField
    {
        public readonly double? Value;
        public readonly bool Stale;

        public NumberField(double? value, bool stale)
        {
            Value = value;
            Stale = stale;
        }
    }

    /// <summary>A text, or null when unknown. Stale when it stopped updating.</summary>
    public readonly struct TextField
    {
        public readonly string Value;
        public readonly bool Stale;

        public TextField(string value, bool stale)
        {
            Value = value;
            Stale = stale;
        }
    }

    /// <summary>A yes or no, or null when unknown. Stale when it stopped updating.</summary>
    public readonly struct FlagField
    {
        public readonly bool? Value;
        public readonly bool Stale;

        public FlagField(bool? value, bool stale)
        {
            Value = value;
            Stale = stale;
        }
    }

    /// <summary>Every telemetry field, in SI units: radians, metres, m/s, volts, amperes.</summary>
    public sealed class TelemetryFields
    {
        public NumberField RollRad;
        public NumberField PitchRad;
        public NumberField YawRad;
        public NumberField RollRateRadS;
        public NumberField PitchRateRadS;
        public NumberField YawRateRadS;
        public NumberField AirspeedMS;
        public NumberField GroundspeedMS;
        public NumberField ClimbRateMS;
        public NumberField HeadingRad;
        public NumberField ThrottlePercent;
        public NumberField AltitudeRelM;
        public NumberField BatteryVoltageV;
        public NumberField BatteryCurrentA;
        public NumberField BatteryRemainingPercent;
        public TextField FlightMode;
        public FlagField Armed;
        public TextField VtolState;
        public TextField LandedState;
        public NumberField GimbalPitchRad;
        public NumberField GimbalYawRad;
    }

    public sealed class LinkState
    {
        /// <summary>The bridge has an open MAVLink connection.</summary>
        public bool Connected;

        /// <summary>No HEARTBEAT for more than 2 s, or none yet: show LINK LOST.</summary>
        public bool Lost;

        /// <summary>Seconds since the last HEARTBEAT, or null before the first one.</summary>
        public double? HeartbeatAgeS;
    }

    /// <summary>Only in frames from fly-replay, which plays a recorded flight.</summary>
    public sealed class ReplayInfo
    {
        public string Log;
        public double PositionS;
        public double DurationS;
    }

    /// <summary>The cockpit sticks ("controls") or the head tracker ("head"), SITL only.</summary>
    public sealed class InputStatus
    {
        /// <summary>"active", "lost" or "off".</summary>
        public string State;

        /// <summary>Why it is lost or off, or null when active.</summary>
        public string Detail;
    }

    public sealed class TelemetryFrame
    {
        public double TimeMonotonicS;
        public double TimeUnixS;

        /// <summary>"sitl" (the simulator) or "vehicle" (the real aircraft).</summary>
        public string Source;

        public LinkState Link;
        public TelemetryFields Fields;

        /// <summary>null unless the frame comes from a recording.</summary>
        public ReplayInfo Replay;

        /// <summary>null unless the bridge is connected to SITL.</summary>
        public InputStatus Controls;

        /// <summary>null unless the bridge is connected to SITL.</summary>
        public InputStatus Head;
    }

    public static class TelemetryReader
    {
        public const int FrameVersion = 1;

        public static readonly string[] VtolStates =
        {
            "undefined", "transition_to_fixed_wing", "transition_to_multicopter", "multicopter", "fixed_wing",
        };

        public static readonly string[] LandedStates = { "undefined", "on_ground", "in_air", "takeoff", "landing" };

        public static readonly string[] InputStates = { "active", "lost", "off" };

        /// <summary>Every field, in the order of the schema's required list.</summary>
        public static readonly string[] FieldNames =
        {
            "roll_rad", "pitch_rad", "yaw_rad", "roll_rate_rad_s", "pitch_rate_rad_s", "yaw_rate_rad_s",
            "airspeed_m_s", "groundspeed_m_s", "climb_rate_m_s", "heading_rad", "throttle_percent",
            "altitude_rel_m", "battery_voltage_v", "battery_current_a", "battery_remaining_percent",
            "flight_mode", "armed", "vtol_state", "landed_state", "gimbal_pitch_rad", "gimbal_yaw_rad",
        };

        /// <summary>Read one WebSocket message from the bridge.</summary>
        /// <returns>false with a reason in `error` when it is not a usable frame.</returns>
        public static bool TryParse(string text, out TelemetryFrame frame, out string error)
        {
            return TryParse(text, out frame, out error, out _);
        }

        /// <summary>Like TryParse(text, frame, error). When the message is a telemetry frame
        /// of another version, `otherVersion` says which one, so the HUD can ask for an
        /// update instead of only saying the frames are not usable.</summary>
        public static bool TryParse(string text, out TelemetryFrame frame, out string error, out double? otherVersion)
        {
            frame = null;
            otherVersion = null;
            JToken data;
            try
            {
                // DateParseHandling.None: keep texts that look like dates as texts.
                using (var reader = new JsonTextReader(new StringReader(text ?? string.Empty)))
                {
                    reader.DateParseHandling = DateParseHandling.None;
                    reader.FloatParseHandling = FloatParseHandling.Double;
                    data = JToken.ReadFrom(reader);
                }
            }
            catch (JsonException)
            {
                error = "not JSON";
                return false;
            }
            if (TryRead(data, out frame, out error))
            {
                return true;
            }
            if (data is JObject root
                && IsText(root["type"], "telemetry")
                && TryNumber(root["version"], out var version)
                && version != FrameVersion)
            {
                otherVersion = version;
            }
            return false;
        }

        /// <summary>Check decoded JSON and return it as a frame.</summary>
        public static bool TryRead(JToken data, out TelemetryFrame frame, out string error)
        {
            frame = null;
            error = Check(data, out var built);
            if (error != null)
            {
                return false;
            }
            frame = built;
            return true;
        }

        private static string Check(JToken data, out TelemetryFrame frame)
        {
            frame = null;
            if (!(data is JObject root))
            {
                return "not a JSON object";
            }
            if (!IsText(root["type"], "telemetry"))
            {
                return "type is not \"telemetry\"";
            }
            if (!TryNumber(root["version"], out var version) || version != FrameVersion)
            {
                return $"version is {Describe(root["version"])}, this app reads {FrameVersion}";
            }
            if (!TryTime(root["time_monotonic_s"], out var monotonic))
            {
                return "time_monotonic_s is not a time";
            }
            if (!TryTime(root["time_unix_s"], out var unix))
            {
                return "time_unix_s is not a time";
            }
            var source = root["source"];
            if (!IsText(source, "sitl") && !IsText(source, "vehicle"))
            {
                return "source is unknown";
            }

            if (!(root["link"] is JObject link))
            {
                return "link is missing";
            }
            if (!TryFlag(link["connected"], out var connected))
            {
                return "link.connected is not a boolean";
            }
            if (!TryFlag(link["lost"], out var lost))
            {
                return "link.lost is not a boolean";
            }
            double? heartbeatAge = null;
            var age = link["heartbeat_age_s"];
            if (!IsNull(age))
            {
                if (!TryTime(age, out var seconds))
                {
                    return "link.heartbeat_age_s is not a time";
                }
                heartbeatAge = seconds;
            }

            ReplayInfo replay = null;
            var rawReplay = root["replay"];
            if (rawReplay != null)
            {
                if (!(rawReplay is JObject r)
                    || r["log"]?.Type != JTokenType.String
                    || !TryTime(r["position_s"], out var position)
                    || !TryTime(r["duration_s"], out var duration))
                {
                    return "replay is not a valid replay key";
                }
                replay = new ReplayInfo { Log = (string)r["log"], PositionS = position, DurationS = duration };
            }

            if (!TryInput(root["controls"], out var controls))
            {
                return "controls is not a valid controls key";
            }
            if (!TryInput(root["head"], out var head))
            {
                return "head is not a valid head key";
            }

            if (!(root["fields"] is JObject raw))
            {
                return "fields is missing";
            }
            var fields = new TelemetryFields();
            foreach (var name in FieldNames)
            {
                var problem = ReadField(raw[name], name, fields);
                if (problem != null)
                {
                    return problem;
                }
            }

            frame = new TelemetryFrame
            {
                TimeMonotonicS = monotonic,
                TimeUnixS = unix,
                Source = (string)source,
                Link = new LinkState { Connected = connected, Lost = lost, HeartbeatAgeS = heartbeatAge },
                Fields = fields,
                Replay = replay,
                Controls = controls,
                Head = head,
            };
            return null;
        }

        private static string ReadField(JToken token, string name, TelemetryFields fields)
        {
            var missing = $"field {name} is missing or has the wrong type";
            if (!(token is JObject field) || !TryFlag(field["stale"], out var stale))
            {
                return missing;
            }
            var value = field["value"];
            var isNull = IsNull(value);
            switch (name)
            {
                case "flight_mode":
                    if (!isNull && value.Type != JTokenType.String)
                    {
                        return missing;
                    }
                    fields.FlightMode = new TextField(isNull ? null : (string)value, stale);
                    return null;
                case "armed":
                    if (!isNull && value.Type != JTokenType.Boolean)
                    {
                        return missing;
                    }
                    fields.Armed = new FlagField(isNull ? (bool?)null : (bool)value, stale);
                    return null;
                case "vtol_state":
                case "landed_state":
                    if (!isNull && value.Type != JTokenType.String)
                    {
                        return missing;
                    }
                    var allowed = name == "vtol_state" ? VtolStates : LandedStates;
                    var state = isNull ? null : OneOf(allowed, (string)value);
                    if (name == "vtol_state")
                    {
                        fields.VtolState = new TextField(state, stale);
                    }
                    else
                    {
                        fields.LandedState = new TextField(state, stale);
                    }
                    return null;
                default:
                    double? number = null;
                    if (!isNull)
                    {
                        if (!TryNumber(value, out var parsed))
                        {
                            return missing;
                        }
                        number = parsed;
                    }
                    SetNumber(fields, name, new NumberField(number, stale));
                    return null;
            }
        }

        private static void SetNumber(TelemetryFields f, string name, NumberField value)
        {
            switch (name)
            {
                case "roll_rad": f.RollRad = value; break;
                case "pitch_rad": f.PitchRad = value; break;
                case "yaw_rad": f.YawRad = value; break;
                case "roll_rate_rad_s": f.RollRateRadS = value; break;
                case "pitch_rate_rad_s": f.PitchRateRadS = value; break;
                case "yaw_rate_rad_s": f.YawRateRadS = value; break;
                case "airspeed_m_s": f.AirspeedMS = value; break;
                case "groundspeed_m_s": f.GroundspeedMS = value; break;
                case "climb_rate_m_s": f.ClimbRateMS = value; break;
                case "heading_rad": f.HeadingRad = value; break;
                case "throttle_percent": f.ThrottlePercent = value; break;
                case "altitude_rel_m": f.AltitudeRelM = value; break;
                case "battery_voltage_v": f.BatteryVoltageV = value; break;
                case "battery_current_a": f.BatteryCurrentA = value; break;
                case "battery_remaining_percent": f.BatteryRemainingPercent = value; break;
                case "gimbal_pitch_rad": f.GimbalPitchRad = value; break;
                case "gimbal_yaw_rad": f.GimbalYawRad = value; break;
                default: throw new ArgumentException($"{name} is not a number field", nameof(name));
            }
        }

        private static bool TryInput(JToken token, out InputStatus status)
        {
            status = null;
            if (token == null)
            {
                return true; // absent: the bridge has no such input
            }
            if (!(token is JObject input) || input["state"]?.Type != JTokenType.String)
            {
                return false;
            }
            var state = (string)input["state"];
            if (Array.IndexOf(InputStates, state) < 0)
            {
                return false;
            }
            var detail = input["detail"];
            if (detail == null || (!IsNull(detail) && detail.Type != JTokenType.String))
            {
                return false;
            }
            status = new InputStatus { State = state, Detail = IsNull(detail) ? null : (string)detail };
            return true;
        }

        private static string OneOf(string[] allowed, string value)
        {
            return Array.IndexOf(allowed, value) >= 0 ? value : "undefined";
        }

        private static bool IsNull(JToken token)
        {
            return token != null && token.Type == JTokenType.Null;
        }

        private static bool IsText(JToken token, string text)
        {
            return token != null && token.Type == JTokenType.String && (string)token == text;
        }

        private static bool TryFlag(JToken token, out bool value)
        {
            value = false;
            if (token == null || token.Type != JTokenType.Boolean)
            {
                return false;
            }
            value = (bool)token;
            return true;
        }

        private static bool TryNumber(JToken token, out double value)
        {
            value = 0;
            if (token == null || (token.Type != JTokenType.Integer && token.Type != JTokenType.Float))
            {
                return false;
            }
            value = (double)token;
            return !double.IsNaN(value) && !double.IsInfinity(value);
        }

        private static bool TryTime(JToken token, out double seconds)
        {
            return TryNumber(token, out seconds) && seconds >= 0;
        }

        private static string Describe(JToken token)
        {
            return token == null ? "missing" : token.ToString(Formatting.None);
        }
    }
}
