// Telemetry frames for the tests, with the same defaults as the cockpit display's tests
// (ground/cockpit_display/tests/helpers.ts): a QHOVER quadplane on the ground in SITL, no
// battery and no gimbal. Valid against the schema; tests change what they need.

using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace ImmersiveFly.Vr.Core.Tests
{
    internal static class Frames
    {
        public static JObject Make()
        {
            var fields = new JObject();
            foreach (var name in TelemetryReader.FieldNames)
            {
                fields[name] = new JObject { ["value"] = Default(name), ["stale"] = false };
            }
            return new JObject
            {
                ["type"] = "telemetry",
                ["version"] = 1,
                ["time_monotonic_s"] = 100.0,
                ["time_unix_s"] = 1800000100.0,
                ["source"] = "sitl",
                ["link"] = new JObject { ["connected"] = true, ["lost"] = false, ["heartbeat_age_s"] = 0.2 },
                ["fields"] = fields,
            };
        }

        /// <summary>Set one field's value.</summary>
        public static JObject With(this JObject frame, string field, JToken value)
        {
            frame["fields"][field]["value"] = value ?? JValue.CreateNull();
            return frame;
        }

        /// <summary>Mark one field stale.</summary>
        public static JObject Stale(this JObject frame, string field)
        {
            frame["fields"][field]["stale"] = true;
            return frame;
        }

        public static string Text(this JObject frame)
        {
            return frame.ToString(Formatting.None);
        }

        private static JToken Default(string name)
        {
            switch (name)
            {
                case "battery_voltage_v":
                case "battery_current_a":
                case "battery_remaining_percent":
                case "gimbal_pitch_rad":
                case "gimbal_yaw_rad":
                    return JValue.CreateNull();
                case "throttle_percent":
                    return 0;
                case "flight_mode":
                    return "QHOVER";
                case "armed":
                    return false;
                case "vtol_state":
                    return "multicopter";
                case "landed_state":
                    return "on_ground";
                default:
                    return 0.0;
            }
        }
    }
}
