// The real scene against a fake bridge and a fake fly-video (FakeVideo): the camera pictures
// show on the video panel, placed where the camera pointed when each was taken and as wide
// as the camera sees (display anchoring, docs/video.md), and the stand-in comes back when the
// pictures stop. The panel's label stays above the picture, off fly-video's caption.

using System.Collections;
using System.Linq;
using ImmersiveFly.Vr.App;
using ImmersiveFly.Vr.Core;
using NUnit.Framework;
using TMPro;
using UnityEngine;
using UnityEngine.SceneManagement;
using UnityEngine.TestTools;
using UnityEngine.UI;
using static ImmersiveFly.Vr.PlayModeTests.PlayHelpers;
using Object = UnityEngine.Object;

namespace ImmersiveFly.Vr.PlayModeTests
{
    public class VideoPlayTests
    {
        private const int Width = 960;
        private const int Height = 540;

        /// <summary>A 960 by 540 JPEG like fly-video's: a color ramp.</summary>
        private static byte[] Jpeg()
        {
            var texture = new Texture2D(Width, Height, TextureFormat.RGB24, false);
            try
            {
                var pixels = new Color32[Width * Height];
                for (var y = 0; y < Height; y++)
                {
                    for (var x = 0; x < Width; x++)
                    {
                        pixels[y * Width + x] = new Color32((byte)(x * 255 / Width), (byte)(y * 255 / Height), 140, 255);
                    }
                }
                texture.SetPixels32(pixels);
                texture.Apply();
                return ImageConversion.EncodeToJPG(texture, 80);
            }
            finally
            {
                Object.Destroy(texture);
            }
        }

        private static float PanelYaw(VideoPanel panel)
        {
            Direction(panel.transform.localPosition, out var yaw, out _);
            return yaw;
        }

        private static float PanelPitch(VideoPanel panel)
        {
            Direction(panel.transform.localPosition, out _, out var pitch);
            return pitch;
        }

        private static string Showing(VideoPanel panel)
        {
            return panel.Shown == null
                ? "The panel has not drawn yet."
                : "The panel shows \"" + panel.Shown.Label + "\" at yaw " + PanelYaw(panel).ToString("F1") + ", pitch "
                    + PanelPitch(panel).ToString("F1") + ", " + panel.SizeMm.x.ToString("F0") + " by " + panel.SizeMm.y.ToString("F0") + " mm.";
        }

        /// <summary>
        /// The label's letters, as drawn, lie wholly above the picture and start at its left
        /// edge, so they never cover what the picture shows (fly-video writes its caption at
        /// the top left). Measured in the panel's canvas, in millimeters, from the line's
        /// lowest point (TextMesh Pro's descender line), and the whole line shows.
        /// </summary>
        private static void AssertLabelAbovePicture(VideoPanel panel)
        {
            var picture = panel.GetComponentsInChildren<RawImage>(true).Single(i => i.name == "Picture").rectTransform;
            var label = panel.GetComponentsInChildren<TMP_Text>(true).Single(t => t.name == "Label");
            label.ForceMeshUpdate();
            var letters = label.textBounds;
            var at = label.rectTransform.localPosition;
            var bottom = at.y + letters.min.y;
            var left = at.x + letters.min.x;
            var pictureTop = picture.localPosition.y + picture.rect.yMax;
            var pictureLeft = picture.localPosition.x + picture.rect.xMin;
            var where = "The label \"" + label.text + "\" is drawn from " + bottom.ToString("F1") + " to " + (at.y + letters.max.y).ToString("F1")
                + " mm up and from " + left.ToString("F1") + " mm across; the picture's top edge is at " + pictureTop.ToString("F1")
                + " mm, its left edge at " + pictureLeft.ToString("F1") + " mm.";
            Assert.That(label.textInfo.characterCount, Is.GreaterThan(0), where);
            Assert.That(label.isTextTruncated, Is.False, "The whole line shows. " + where);
            Assert.That(bottom, Is.GreaterThan(pictureTop), "The label is above the picture, not on it. " + where);
            Assert.That(bottom - pictureTop, Is.LessThan(30f), "It is close to the picture. " + where);
            Assert.That(left, Is.EqualTo(pictureLeft).Within(1f), "It starts at the picture's left edge. " + where);
        }

        [UnityTest]
        public IEnumerator ThePicturesGoWhereTheCameraPointedAndTheStandInComesBackWhenTheyStop()
        {
            // Meta's SDK logs errors when there is no headset; this test checks the app's own work.
            LogAssert.ignoreFailingMessages = true;
            using (var bridge = new FakeBridge())
            using (var video = new FakeVideo(Jpeg(), Width, Height))
            {
                CockpitApp.SettingsFile = Settings(bridge.TelemetryPort, bridge.HeadPort, video.Port);
                try
                {
                    // Flying east (heading 90) with the gimbal 30 right and 10 down: the camera
                    // looks toward 120, 10 down, and each picture says so.
                    var flying = Frame("FBWA", 12.3, 90, 30, -10);
                    video.Camera(120, -10);
                    SceneManager.LoadScene("Cockpit");
                    yield return Until(() => bridge.Connected, 10, "the app to open the telemetry WebSocket");
                    var panel = Object.FindFirstObjectByType<VideoPanel>();
                    var feed = Object.FindFirstObjectByType<VideoFeed>();
                    var standIn = Object.FindFirstObjectByType<StandInWorld>();
                    var picture = panel.GetComponentsInChildren<RawImage>(true).Single(i => i.name == "Picture");

                    // The picture goes 30 degrees right of the nose and 10 down, where the
                    // camera pointed, as wide as the camera sees: 64 degrees is 2 m at 1.6 m.
                    yield return UntilSending(
                        bridge,
                        flying,
                        () => panel.Shown != null && panel.Shown.ShowVideo && Mathf.Abs(PanelYaw(panel) - 30f) < 0.1f,
                        10,
                        "the camera picture on the panel",
                        () => Showing(panel));
                    Assert.That(panel.Shown.Label, Is.EqualTo("SIMULATED CAMERA  ·  30° right  ·  10° down"));
                    Assert.That(panel.Shown.Tone, Is.EqualTo(VideoTone.Info));
                    Assert.That(PanelYaw(panel), Is.EqualTo(30f).Within(0.5f));
                    Assert.That(PanelPitch(panel), Is.EqualTo(-10f).Within(0.5f));
                    Assert.That(panel.SizeMm.x, Is.EqualTo(2000f).Within(1f));
                    Assert.That(panel.SizeMm.y, Is.EqualTo(1125f).Within(1f));
                    AssertLabelAbovePicture(panel);
                    Assert.That(picture.texture, Is.Not.Null);
                    Assert.That(picture.texture.name, Does.StartWith("Camera picture "));
                    Assert.That(picture.texture.width, Is.EqualTo(Width));
                    Assert.That(picture.texture.height, Is.EqualTo(Height));
                    Assert.That(standIn.Camera.enabled, Is.False, "the stand-in camera rests while the video shows");
                    Assert.That(feed.Poll.Latest.Session, Is.EqualTo("fakevideo0001"));
                    Assert.That(feed.Poll.Failures, Is.EqualTo(0), feed.Poll.Problem);

                    // The app asks for the first picture there is, then each time for the next
                    // one after the newest it has.
                    var requests = video.Requests.ToArray();
                    Assert.That(requests.Length, Is.GreaterThanOrEqualTo(2));
                    Assert.That(requests[0], Is.EqualTo("/frame.jpg?wait=2"));
                    Assert.That(requests[1], Is.EqualTo("/frame.jpg?after=1&session=fakevideo0001&wait=2"));

                    // The camera turns to 150: the picture moves to 60 right.
                    video.Camera(150, -10);
                    yield return UntilSending(
                        bridge,
                        flying,
                        () => Mathf.Abs(PanelYaw(panel) - 60f) < 0.1f,
                        5,
                        "the picture to move to 60 right",
                        () => Showing(panel));
                    Assert.That(panel.Shown.Label, Is.EqualTo("SIMULATED CAMERA  ·  60° right  ·  10° down"));
                    Assert.That(PanelPitch(panel), Is.EqualTo(-10f).Within(0.5f));

                    // A camera that sees 90 degrees: the panel is 3.2 m wide at 1.6 m.
                    video.FieldOfView(90);
                    yield return UntilSending(bridge, flying, () => Mathf.Abs(panel.SizeMm.x - 3200f) < 1f, 5, "a 3.2 m panel for a 90 degree camera", () => Showing(panel));
                    Assert.That(panel.SizeMm.y, Is.EqualTo(1800f).Within(1f));
                    AssertLabelAbovePicture(panel);

                    // The test pattern says no direction: straight ahead.
                    video.FieldOfView(64);
                    video.Camera(null, 0, "test");
                    yield return UntilSending(
                        bridge,
                        flying,
                        () => panel.Shown.Label == "TEST PATTERN  ·  direction unknown" && Mathf.Abs(panel.SizeMm.x - 2000f) < 1f,
                        5,
                        "the test pattern",
                        () => Showing(panel));
                    Assert.That(PanelYaw(panel), Is.EqualTo(0f).Within(0.1f));
                    Assert.That(PanelPitch(panel), Is.EqualTo(0f).Within(0.1f));

                    // The pictures stop. After 0.5 s the label turns grey, the last picture still
                    // shown; after 1.5 s the stand-in comes back, where the gimbal points.
                    video.Camera(120, -10);
                    video.NoPictures(true);
                    var stoppedAt = Time.realtimeSinceStartup;
                    yield return UntilSending(bridge, flying, () => panel.Shown.Tone == VideoTone.Stale, 3, "the label to turn grey", () => Showing(panel));
                    Assert.That(panel.Shown.ShowVideo, Is.True, "a late picture still shows");
                    yield return UntilSending(bridge, flying, () => !panel.Shown.ShowVideo, 3, "the stand-in to come back", () => Showing(panel));
                    Assert.That(Time.realtimeSinceStartup - stoppedAt, Is.GreaterThan(1.3f), "the video counts as lost only after 1.5 s");
                    Assert.That(panel.Shown.Label, Is.EqualTo("VIDEO LOST  ·  STAND-IN VIEW  ·  camera 30° right  ·  10° down"));
                    Assert.That(panel.Shown.Tone, Is.EqualTo(VideoTone.Warning));
                    Assert.That(picture.texture, Is.SameAs(standIn.Texture));
                    Assert.That(standIn.Camera.enabled, Is.True, "the stand-in camera draws again");
                    Assert.That(PanelYaw(panel), Is.EqualTo(30f).Within(0.5f));
                    Assert.That(PanelPitch(panel), Is.EqualTo(-10f).Within(0.5f));
                    Assert.That(panel.SizeMm.x, Is.EqualTo(VideoPanel.StandInSizeMm.x).Within(0.01f));
                    Assert.That(panel.SizeMm.y, Is.EqualTo(VideoPanel.StandInSizeMm.y).Within(0.01f));
                    AssertLabelAbovePicture(panel);

                    // fly-video answers 204 No Content after its 2 s wait, and the app asks again.
                    yield return UntilSending(bridge, flying, () => feed.Poll.Problem != null, 5, "fly-video's 204 No Content");
                    Assert.That(feed.Poll.Problem, Is.EqualTo("fly-video made no picture for 2.0 s."));
                    Assert.That(feed.Poll.Failures, Is.EqualTo(0), "a 204 is not a failure");

                    // fly-video starts again, numbering its pictures from 1 in a new session: the
                    // video comes back, and the app asks for the new session's pictures.
                    video.Restart("fakevideo0002");
                    yield return UntilSending(bridge, flying, () => panel.Shown.ShowVideo, 5, "the video to come back", () => Showing(panel));
                    Assert.That(panel.Shown.Label, Is.EqualTo("SIMULATED CAMERA  ·  30° right  ·  10° down"));
                    Assert.That(standIn.Camera.enabled, Is.False);
                    yield return UntilSending(
                        bridge,
                        flying,
                        () => video.Requests.Contains("/frame.jpg?after=1&session=fakevideo0002&wait=2"),
                        2,
                        "the app to ask for the new session's second picture");
                    Assert.That(feed.Poll.Latest.Session, Is.EqualTo("fakevideo0002"));
                    Assert.That(feed.Poll.Failures, Is.EqualTo(0), feed.Poll.Problem);
                }
                finally
                {
                    CockpitApp.SettingsFile = null;
                }
            }
        }

        [UnityTest]
        public IEnumerator WithoutFlyVideoThePanelShowsTheStandInAndTheAppKeepsTrying()
        {
            LogAssert.ignoreFailingMessages = true;
            using (var bridge = new FakeBridge())
            {
                CockpitApp.SettingsFile = Settings(bridge.TelemetryPort, bridge.HeadPort, FreePort());
                try
                {
                    var flying = Frame("FBWA", 12.3, 90, 30, -10);
                    SceneManager.LoadScene("Cockpit");
                    yield return Until(() => bridge.Connected, 10, "the app to open the telemetry WebSocket");
                    var panel = Object.FindFirstObjectByType<VideoPanel>();
                    var feed = Object.FindFirstObjectByType<VideoFeed>();

                    // Nothing listens there: each request fails at once, and the app asks again
                    // once a second.
                    yield return UntilSending(bridge, flying, () => feed.Poll != null && feed.Poll.Failures >= 3, 6, "three failed requests", () => feed.Poll?.Problem);
                    Assert.That(feed.Poll.Problem, Does.StartWith("Can't reach fly-video at " + feed.Poll.BaseUrl + " ("));
                    Assert.That(feed.Poll.Pictures, Is.EqualTo(0));
                    Assert.That(feed.Texture, Is.Null);
                    Assert.That(panel.Shown.ShowVideo, Is.False);
                    Assert.That(panel.Shown.Label, Is.EqualTo("STAND-IN VIEW  ·  NO VIDEO  ·  camera 30° right  ·  10° down"));

                    // No faster than once a second: three more failures take three seconds.
                    var start = Time.realtimeSinceStartup;
                    var failures = feed.Poll.Failures;
                    yield return UntilSending(bridge, flying, () => feed.Poll.Failures >= failures + 3, 6, "three more failed requests");
                    Assert.That(Time.realtimeSinceStartup - start, Is.GreaterThan(2.5f));
                }
                finally
                {
                    CockpitApp.SettingsFile = null;
                }
            }
        }
    }
}
