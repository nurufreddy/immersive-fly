// What the PlayMode tests share: telemetry frames like the bridge sends, a settings file that
// points the app at the fakes, and waiting for something to happen.

using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using ImmersiveFly.Vr.Core;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using UnityEngine;

namespace ImmersiveFly.Vr.PlayModeTests
{
    internal static class PlayHelpers
    {
        public static double Rad(double degrees)
        {
            return degrees * Math.PI / 180;
        }

        /// <summary>A telemetry frame: flying with these values, every field fresh.</summary>
        public static JObject Frame(string mode, double altitude, double headingDeg, double gimbalYawDeg, double gimbalPitchDeg)
        {
            var values = new Dictionary<string, JToken>
            {
                ["flight_mode"] = mode,
                ["armed"] = true,
                ["vtol_state"] = "fixed_wing",
                ["landed_state"] = "in_air",
                ["altitude_rel_m"] = altitude,
                ["yaw_rad"] = Rad(headingDeg),
                ["heading_rad"] = Rad(headingDeg),
                ["airspeed_m_s"] = 16.2,
                ["groundspeed_m_s"] = 15.8,
                ["throttle_percent"] = 42,
                ["battery_voltage_v"] = 12.4,
                ["battery_remaining_percent"] = 80,
                ["gimbal_yaw_rad"] = Rad(gimbalYawDeg),
                ["gimbal_pitch_rad"] = Rad(gimbalPitchDeg),
            };
            var fields = new JObject();
            foreach (var name in TelemetryReader.FieldNames)
            {
                fields[name] = new JObject
                {
                    ["value"] = values.TryGetValue(name, out var value) ? value : (name.StartsWith("battery_", StringComparison.Ordinal) ? JValue.CreateNull() : (JToken)0.0),
                    ["stale"] = false,
                };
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
                ["head"] = new JObject { ["state"] = "active", ["detail"] = null },
            };
        }

        /// <summary>Write a settings.json for the app with these ports on this computer, and
        /// return its path for CockpitApp.SettingsFile.</summary>
        public static string Settings(int telemetryPort, int headPort, int videoPort)
        {
            var path = Path.Combine(Application.temporaryCachePath, "settings.json");
            File.WriteAllText(
                path,
                "{\"bridge_host\": \"127.0.0.1\", \"telemetry_port\": " + telemetryPort + ", \"head_port\": " + headPort
                + ", \"video_port\": " + videoPort + "}");
            return path;
        }

        /// <summary>A port on this computer where nothing listens: the app finds no fly-video
        /// there, even when the real one runs on its usual port.</summary>
        public static int FreePort()
        {
            var listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            var port = ((IPEndPoint)listener.LocalEndpoint).Port;
            listener.Stop();
            return port;
        }

        /// <summary>Wait until done() is true. After `seconds`, fail with what was awaited and,
        /// when given, how things stand then (state()).</summary>
        public static IEnumerator Until(Func<bool> done, float seconds, string what, Func<string> state = null)
        {
            var end = Time.realtimeSinceStartup + seconds;
            while (!done())
            {
                if (Time.realtimeSinceStartup > end)
                {
                    Assert.Fail(GaveUp(seconds, what, state));
                }
                yield return null;
            }
        }

        /// <summary>Like Until, sending the bridge a telemetry frame every 50 ms meanwhile, as
        /// the real one does, so the HUD stays live.</summary>
        public static IEnumerator UntilSending(FakeBridge bridge, JObject frame, Func<bool> done, float seconds, string what, Func<string> state = null)
        {
            var end = Time.realtimeSinceStartup + seconds;
            var sentAt = float.NegativeInfinity;
            while (!done())
            {
                if (Time.realtimeSinceStartup > end)
                {
                    Assert.Fail(GaveUp(seconds, what, state));
                }
                if (Time.realtimeSinceStartup - sentAt >= 0.05f)
                {
                    bridge.Send(frame);
                    sentAt = Time.realtimeSinceStartup;
                }
                yield return null;
            }
        }

        private static string GaveUp(float seconds, string what, Func<string> state)
        {
            return "Gave up after " + seconds + " s waiting for " + what + "." + (state != null ? " " + state() : "");
        }

        /// <summary>Where a direction points: yaw positive right, pitch positive up, in degrees.</summary>
        public static void Direction(Vector3 forward, out float yawDeg, out float pitchDeg)
        {
            yawDeg = Mathf.Atan2(forward.x, forward.z) * Mathf.Rad2Deg;
            pitchDeg = Mathf.Asin(Mathf.Clamp(forward.normalized.y, -1f, 1f)) * Mathf.Rad2Deg;
        }
    }
}
