// The real scene, running without a headset (as in the editor), against a fake bridge:
// telemetry reaches the instruments, the video panel and the stand-in camera turn with the
// gimbal, and head packets go out at about 50 per second, with the angles of the head.

using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using ImmersiveFly.Vr.App;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using TMPro;
using UnityEngine;
using UnityEngine.SceneManagement;
using UnityEngine.TestTools;
using Object = UnityEngine.Object;

namespace ImmersiveFly.Vr.PlayModeTests
{
    public class CockpitPlayTests
    {
        private static double Rad(double degrees)
        {
            return degrees * Math.PI / 180;
        }

        private static JObject Frame(string mode, double altitude, double headingDeg, double gimbalYawDeg, double gimbalPitchDeg)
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
            foreach (var name in ImmersiveFly.Vr.Core.TelemetryReader.FieldNames)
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

        private static IEnumerator Until(Func<bool> done, float seconds, string what)
        {
            var end = Time.realtimeSinceStartup + seconds;
            while (!done())
            {
                if (Time.realtimeSinceStartup > end)
                {
                    Assert.Fail("Gave up after " + seconds + " s waiting for " + what + ".");
                }
                yield return null;
            }
        }

        private static List<JObject> Take(FakeBridge bridge)
        {
            var packets = new List<JObject>();
            while (bridge.HeadPackets.TryDequeue(out var packet))
            {
                packets.Add(packet);
            }
            return packets;
        }

        private static void Direction(Vector3 forward, out float yawDeg, out float pitchDeg)
        {
            yawDeg = Mathf.Atan2(forward.x, forward.z) * Mathf.Rad2Deg;
            pitchDeg = Mathf.Asin(Mathf.Clamp(forward.normalized.y, -1f, 1f)) * Mathf.Rad2Deg;
        }

        [UnityTest]
        public IEnumerator TheCockpitShowsTelemetryAndSendsWhereTheHeadPoints()
        {
            // Meta's SDK logs errors when there is no headset; this test checks the app's own work.
            LogAssert.ignoreFailingMessages = true;
            using (var bridge = new FakeBridge())
            {
                var settings = Path.Combine(Application.temporaryCachePath, "settings.json");
                File.WriteAllText(
                    settings,
                    "{\"bridge_host\": \"127.0.0.1\", \"telemetry_port\": " + bridge.TelemetryPort + ", \"head_port\": " + bridge.HeadPort + "}");
                CockpitApp.SettingsFile = settings;
                try
                {
                    SceneManager.LoadScene("Cockpit");
                    yield return Until(() => bridge.Connected, 10, "the app to open the telemetry WebSocket");

                    // One second of frames: FBWA at 12.3 m flying east, the gimbal 30 degrees
                    // right and 10 down. Head packets are counted from here.
                    Take(bridge);
                    for (var i = 0; i < 20; i++)
                    {
                        bridge.Send(Frame("FBWA", 12.3, 90, 30, -10));
                        yield return new WaitForSecondsRealtime(0.05f);
                    }

                    var app = Object.FindFirstObjectByType<CockpitApp>();
                    Assert.That(app.SettingsProblem, Is.Null);
                    Assert.That(app.View.Alert, Is.Null, app.View.Alert?.Title + " " + app.View.Alert?.Detail);
                    Assert.That(app.View.Mode, Is.EqualTo("FBWA"));
                    Assert.That(app.View.Altitude.Value, Is.EqualTo(12.3).Within(0.01));

                    var texts = Object.FindObjectsByType<TMP_Text>(FindObjectsSortMode.None);
                    Assert.That(texts.Single(t => t.name == "Mode").text, Does.StartWith("FBWA"));
                    Assert.That(texts.Single(t => t.name == "Altitude").text, Does.StartWith("12<size=60%>.3"));
                    Assert.That(texts.Single(t => t.name == "Heading").text, Is.EqualTo("HDG 090°"));

                    // The video panel sits where the camera points: 30 right, 10 down.
                    Direction(Object.FindFirstObjectByType<VideoPanel>().transform.localPosition, out var panelYaw, out var panelPitch);
                    Assert.That(panelYaw, Is.EqualTo(30f).Within(0.5f));
                    Assert.That(panelPitch, Is.EqualTo(-10f).Within(0.5f));

                    // The stand-in camera looks along the heading plus the gimbal: 120, down 10.
                    Direction(Object.FindFirstObjectByType<StandInWorld>().Camera.transform.forward, out var cameraYaw, out var cameraPitch);
                    Assert.That(cameraYaw, Is.EqualTo(120f).Within(0.5f));
                    Assert.That(cameraPitch, Is.EqualTo(-10f).Within(0.5f));

                    // Head packets arrive in order and none is lost (the receiving thread gets a
                    // moment to catch up). Their rate is the next test's job.
                    yield return new WaitForSecondsRealtime(0.1f);
                    var packets = Take(bridge);
                    var sequences = packets.Select(p => (long)p["sequence"]).ToList();
                    Assert.That(sequences, Is.Ordered, "packets arrive in order");
                    Assert.That(sequences.Last() - sequences.First() + 1, Is.EqualTo(sequences.Count), "no packet lost");
                    Assert.That(packets.All(p => (string)p["type"] == "head" && (string)p["state"] == "active"), Is.True);
                    Assert.That((double)packets.Last()["yaw_rad"], Is.EqualTo(0).Within(1e-6));

                    // Turn the head 25 degrees right (here the rig turns, as DesktopLook does
                    // with the keys): the packets say 25 right.
                    Object.FindFirstObjectByType<DesktopLook>().enabled = false;
                    Object.FindFirstObjectByType<OVRCameraRig>().transform.localRotation = Quaternion.Euler(0f, 25f, 0f);
                    yield return new WaitForSecondsRealtime(0.2f);
                    var turned = Take(bridge).Last();
                    Assert.That((double)turned["yaw_rad"], Is.EqualTo(Rad(25)).Within(1e-4));
                    Assert.That((double)turned["pitch_rad"], Is.EqualTo(0).Within(1e-4));

                    // Leaving the app tells the bridge it stopped, three times.
                    Object.Destroy(Object.FindFirstObjectByType<HeadTracking>());
                    yield return new WaitForSecondsRealtime(0.2f);
                    var stopped = Take(bridge).Where(p => (string)p["state"] == "stopped").ToList();
                    Assert.That(stopped.Count, Is.EqualTo(3));
                    Assert.That((string)stopped[0]["detail"], Is.EqualTo("The VR app closed."));
                }
                finally
                {
                    CockpitApp.SettingsFile = null;
                }
            }
        }

        [UnityTest]
        public IEnumerator HeadPacketsGoOutFiftyTimesASecond()
        {
            // Measured where nothing else happens: when the app stalls (the first frames, a
            // garbage collection), it skips the packets it missed instead of sending a burst of
            // old angles, so a busy second has fewer.
            LogAssert.ignoreFailingMessages = true;
            using (var bridge = new FakeBridge())
            {
                var settings = Path.Combine(Application.temporaryCachePath, "settings.json");
                File.WriteAllText(
                    settings,
                    "{\"bridge_host\": \"127.0.0.1\", \"telemetry_port\": " + bridge.TelemetryPort + ", \"head_port\": " + bridge.HeadPort + "}");
                CockpitApp.SettingsFile = settings;
                try
                {
                    SceneManager.LoadScene("Cockpit");
                    yield return null;
                    var tracking = Object.FindFirstObjectByType<HeadTracking>();
                    // The first frames of a play session stall (scripts, assets, OpenXR looking
                    // for a headset), so measure once the app runs steadily.
                    yield return Until(() => tracking.PacketsSent >= 25, 20, "the app to send its first 25 head packets");
                    var tries = new List<string>();
                    for (var attempt = 0; attempt < 3; attempt++)
                    {
                        var sendTimes = new List<double>();
                        var lastSent = tracking.PacketsSent;
                        var longestFrameMs = 0.0;
                        var start = Time.realtimeSinceStartupAsDouble;
                        while (Time.realtimeSinceStartupAsDouble - start < 1.0)
                        {
                            yield return null;
                            longestFrameMs = Math.Max(longestFrameMs, Time.unscaledDeltaTime * 1000.0);
                            if (tracking.PacketsSent != lastSent)
                            {
                                sendTimes.Add(Time.realtimeSinceStartupAsDouble);
                                lastSent = tracking.PacketsSent;
                            }
                        }
                        var gapsMs = sendTimes.Zip(sendTimes.Skip(1), (a, b) => (b - a) * 1000).ToList();
                        var summary = sendTimes.Count + " packets, longest frame " + longestFrameMs.ToString("F1") + " ms";
                        if (gapsMs.Count > 0)
                        {
                            summary += ", gaps " + gapsMs.Min().ToString("F1") + " to " + gapsMs.Max().ToString("F1") + " ms";
                        }
                        if (longestFrameMs > 50.0)
                        {
                            tries.Add(summary); // a stall in this second: measure again
                            continue;
                        }
                        Assert.That(sendTimes.Count, Is.InRange(45, 51), summary);
                        Assert.That(gapsMs.Average(), Is.InRange(19.5, 22.0), summary);
                        Assert.That(gapsMs.Min(), Is.GreaterThanOrEqualTo(19.0), "no bursts: " + summary);
                        yield break;
                    }
                    Assert.Fail("Every second measured had a frame longer than 50 ms: " + string.Join("; ", tries));
                }
                finally
                {
                    CockpitApp.SettingsFile = null;
                }
            }
        }
    }
}
