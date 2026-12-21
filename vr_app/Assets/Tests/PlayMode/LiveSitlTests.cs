// The whole loop against the real stack: SITL with its simulated gimbal, the bridge, and
// fly-video. Start it first with `docker compose up` from the repo root, then run the PlayMode
// tests with IMMERSIVE_FLY_LIVE=1 (vr_app/README.md). Without it these tests are skipped, like
// the bridge's live tests.
//
// The tests turn the head (the camera rig, as DesktopLook does without a headset) and wait
// for the simulated gimbal to follow in the telemetry, and for the video panel to move there:
// first with the stand-in picture (the app pointed away from fly-video), then with fly-video's
// pictures. They print how long each loop took.

using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using ImmersiveFly.Vr.App;
using ImmersiveFly.Vr.Core;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.SceneManagement;
using UnityEngine.TestTools;
using static ImmersiveFly.Vr.PlayModeTests.PlayHelpers;
using Object = UnityEngine.Object;

namespace ImmersiveFly.Vr.PlayModeTests
{
    public class LiveSitlTests
    {
        private const float TurnToleranceDeg = 3f;

        private static void RequireTheStack()
        {
            if (Environment.GetEnvironmentVariable("IMMERSIVE_FLY_LIVE") != "1")
            {
                Assert.Ignore("Start the stack (docker compose up) and set IMMERSIVE_FLY_LIVE=1 to run this test.");
            }
        }

        private static float CameraYawDeg(CockpitApp app)
        {
            return app.View.Camera == null ? float.NaN : (float)(app.View.Camera.Yaw * 180 / Math.PI);
        }

        private static float CameraPitchDeg(CockpitApp app)
        {
            return app.View.Camera == null ? float.NaN : (float)(app.View.Camera.Pitch * 180 / Math.PI);
        }

        private static float PanelYawDeg(VideoPanel panel)
        {
            Direction(panel.transform.localPosition, out var yaw, out _);
            return yaw;
        }

        private static IEnumerator Look(Transform rig, CockpitApp app, float yawDeg, float pitchDeg, string what)
        {
            // Unity turns x first (a positive x looks down), then y (a positive y turns right).
            rig.localRotation = Quaternion.Euler(-pitchDeg, yawDeg, 0f);
            var start = Time.realtimeSinceStartup;
            yield return Until(
                () => Mathf.Abs(CameraYawDeg(app) - yawDeg) < TurnToleranceDeg && Mathf.Abs(CameraPitchDeg(app) - pitchDeg) < TurnToleranceDeg,
                10,
                "the gimbal to " + what,
                () => "It is at yaw " + CameraYawDeg(app) + ", pitch " + CameraPitchDeg(app) + ".");
            TestContext.WriteLine("Head to gimbal to telemetry, " + what + ": " + (Time.realtimeSinceStartup - start).ToString("F2") + " s");
        }

        /// <summary>Load the cockpit and wait until the simulator's telemetry is live and the
        /// bridge has the head packets.</summary>
        private static IEnumerator OpenTheCockpit()
        {
            SceneManager.LoadScene("Cockpit");
            yield return null;
            var app = Object.FindFirstObjectByType<CockpitApp>();
            yield return Until(() => app.View.Alert == null && app.View.Source == "sitl", 30, "live telemetry from the simulator");
            yield return Until(() => app.View.Camera != null && app.View.Camera.Live, 30, "the simulated gimbal to report where it points");
            yield return Until(() => app.View.Head != null && app.View.Head.State == "active", 10, "the bridge to say head tracking is active");
        }

        [UnityTest]
        public IEnumerator TurningTheHeadTurnsTheSimulatedGimbal()
        {
            RequireTheStack();
            LogAssert.ignoreFailingMessages = true;
            // The bridge on this computer at its usual ports, and fly-video where it does not
            // run, so the panel shows the stand-in.
            CockpitApp.SettingsFile = Settings(BridgeSettings.DefaultTelemetryPort, BridgeSettings.DefaultHeadPort, FreePort());
            try
            {
                yield return OpenTheCockpit();
                var app = Object.FindFirstObjectByType<CockpitApp>();

                Object.FindFirstObjectByType<DesktopLook>().enabled = false;
                var rig = Object.FindFirstObjectByType<OVRCameraRig>().transform;
                yield return Look(rig, app, 40f, 0f, "40 degrees right");

                // The stand-in picture follows the camera.
                var panel = Object.FindFirstObjectByType<VideoPanel>();
                Assert.That(panel.Shown.ShowVideo, Is.False);
                Assert.That(PanelYawDeg(panel), Is.EqualTo(CameraYawDeg(app)).Within(1f));

                yield return Look(rig, app, -30f, -20f, "30 degrees left and 20 down");
                yield return Look(rig, app, 0f, 0f, "straight ahead");

                // Closing head tracking tells the bridge it stopped.
                Object.Destroy(Object.FindFirstObjectByType<HeadTracking>());
                yield return Until(() => app.View.Head == null, 5, "the bridge to say head tracking is off");
            }
            finally
            {
                CockpitApp.SettingsFile = null;
            }
        }

        [UnityTest]
        public IEnumerator FlyVideosPicturesFollowTheHead()
        {
            RequireTheStack();
            LogAssert.ignoreFailingMessages = true;
            // No settings file: the bridge and fly-video on this computer, at their usual ports.
            var none = Path.Combine(Application.temporaryCachePath, "no-settings.json");
            File.Delete(none);
            CockpitApp.SettingsFile = none;
            try
            {
                yield return OpenTheCockpit();
                var app = Object.FindFirstObjectByType<CockpitApp>();
                var panel = Object.FindFirstObjectByType<VideoPanel>();
                var feed = Object.FindFirstObjectByType<VideoFeed>();
                yield return Until(
                    () => panel.Shown != null && panel.Shown.ShowVideo && panel.Shown.Label.StartsWith("SIMULATED CAMERA", StringComparison.Ordinal),
                    30,
                    "fly-video's simulated camera on the panel (is the video service running?)",
                    () => "The panel shows \"" + panel.Shown?.Label + "\"; fly-video: " + (feed.Poll?.Problem ?? "no problem") + ".");
                TestContext.WriteLine("Pictures from " + feed.Poll.BaseUrl + ", session " + feed.Poll.Latest.Session + ", " + feed.Texture.width + " by " + feed.Texture.height);

                // For two seconds: how many pictures come, and how old the newest one is (from
                // fly-video making it to now, which includes waiting for the next one).
                var countedFrom = feed.Poll.Pictures;
                var since = Time.realtimeSinceStartup;
                var agesMs = new List<double>();
                while (Time.realtimeSinceStartup - since < 2f)
                {
                    yield return null;
                    agesMs.Add((DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0 - feed.Poll.Latest.TimeUnixS) * 1000);
                }
                var perSecond = (feed.Poll.Pictures - countedFrom) / (Time.realtimeSinceStartup - since);
                agesMs.Sort();
                TestContext.WriteLine(
                    "Pictures per second: " + perSecond.ToString("F1") + ". The newest picture was " + agesMs[agesMs.Count / 2].ToString("F0")
                    + " ms old (median), at most " + agesMs[agesMs.Count - 1].ToString("F0") + " ms.");
                Assert.That(perSecond, Is.GreaterThan(15f), "fly-video makes 30 per second, and the app should get most of them");

                // Turn the head: the gimbal follows, fly-video draws what the camera sees from
                // there, and the picture moves to where it was taken.
                Object.FindFirstObjectByType<DesktopLook>().enabled = false;
                var rig = Object.FindFirstObjectByType<OVRCameraRig>().transform;
                foreach (var yaw in new[] { 40f, 0f })
                {
                    rig.localRotation = Quaternion.Euler(0f, yaw, 0f);
                    var start = Time.realtimeSinceStartup;
                    yield return Until(
                        () => panel.Shown.ShowVideo && Mathf.Abs(PanelYawDeg(panel) - yaw) < TurnToleranceDeg,
                        10,
                        "the camera picture to move to yaw " + yaw,
                        () => "The panel shows \"" + panel.Shown.Label + "\" at yaw " + PanelYawDeg(panel) + "; the gimbal is at " + CameraYawDeg(app) + ".");
                    TestContext.WriteLine("Head to gimbal to fly-video to the panel, to yaw " + yaw + ": " + (Time.realtimeSinceStartup - start).ToString("F2") + " s");
                }

                Object.Destroy(Object.FindFirstObjectByType<HeadTracking>());
                yield return Until(() => app.View.Head == null, 5, "the bridge to say head tracking is off");
            }
            finally
            {
                CockpitApp.SettingsFile = null;
            }
        }
    }
}
