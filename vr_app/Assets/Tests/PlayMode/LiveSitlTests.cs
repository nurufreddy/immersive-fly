// The whole loop against the real stack: SITL with its simulated gimbal, and the bridge.
// Start it first with `docker compose up` from the repo root, then run the PlayMode tests
// with IMMERSIVE_FLY_LIVE=1 (vr_app/README.md). Without it this test is skipped, like the
// bridge's live tests.
//
// The test turns the head (the camera rig, as DesktopLook does without a headset) and waits
// for the simulated gimbal to follow in the telemetry, and for the video panel to move there.
// It prints how long the head to gimbal to telemetry loop took.

using System;
using System.Collections;
using System.IO;
using ImmersiveFly.Vr.App;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.SceneManagement;
using UnityEngine.TestTools;
using Object = UnityEngine.Object;

namespace ImmersiveFly.Vr.PlayModeTests
{
    public class LiveSitlTests
    {
        private const float TurnToleranceDeg = 3f;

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

        private static float CameraYawDeg(CockpitApp app)
        {
            return app.View.Camera == null ? float.NaN : (float)(app.View.Camera.Yaw * 180 / Math.PI);
        }

        private static float CameraPitchDeg(CockpitApp app)
        {
            return app.View.Camera == null ? float.NaN : (float)(app.View.Camera.Pitch * 180 / Math.PI);
        }

        private static IEnumerator Look(Transform rig, CockpitApp app, float yawDeg, float pitchDeg, string what)
        {
            // Unity turns x first (a positive x looks down), then y (a positive y turns right).
            rig.localRotation = Quaternion.Euler(-pitchDeg, yawDeg, 0f);
            var start = Time.realtimeSinceStartup;
            yield return Until(
                () => Mathf.Abs(CameraYawDeg(app) - yawDeg) < TurnToleranceDeg && Mathf.Abs(CameraPitchDeg(app) - pitchDeg) < TurnToleranceDeg,
                10,
                "the gimbal to " + what + " (it is at yaw " + CameraYawDeg(app) + ", pitch " + CameraPitchDeg(app) + ")");
            TestContext.WriteLine("Head to gimbal to telemetry, " + what + ": " + (Time.realtimeSinceStartup - start).ToString("F2") + " s");
        }

        [UnityTest]
        public IEnumerator TurningTheHeadTurnsTheSimulatedGimbal()
        {
            if (Environment.GetEnvironmentVariable("IMMERSIVE_FLY_LIVE") != "1")
            {
                Assert.Ignore("Start the stack (docker compose up) and set IMMERSIVE_FLY_LIVE=1 to run this test.");
            }
            LogAssert.ignoreFailingMessages = true;
            // No settings file: the bridge on this computer, at its usual ports.
            var none = Path.Combine(Application.temporaryCachePath, "no-settings.json");
            File.Delete(none);
            CockpitApp.SettingsFile = none;
            try
            {
                SceneManager.LoadScene("Cockpit");
                yield return null;
                var app = Object.FindFirstObjectByType<CockpitApp>();
                yield return Until(() => app.View.Alert == null && app.View.Source == "sitl", 30, "live telemetry from the simulator");
                yield return Until(() => app.View.Camera != null && app.View.Camera.Live, 30, "the simulated gimbal to report where it points");
                yield return Until(() => app.View.Head != null && app.View.Head.State == "active", 10, "the bridge to say head tracking is active");

                Object.FindFirstObjectByType<DesktopLook>().enabled = false;
                var rig = Object.FindFirstObjectByType<OVRCameraRig>().transform;
                yield return Look(rig, app, 40f, 0f, "40 degrees right");

                // The picture follows the camera.
                var panel = Object.FindFirstObjectByType<VideoPanel>().transform.localPosition;
                Assert.That(Mathf.Atan2(panel.x, panel.z) * Mathf.Rad2Deg, Is.EqualTo(CameraYawDeg(app)).Within(1f));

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
    }
}
