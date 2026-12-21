// The video panel: fly-video's picture goes where the camera pointed when it was taken, seen
// from the cockpit, as wide as the camera sees, and the stand-in comes back without video.
// Directions are checked by turning Unity's forward and right with the angles the app gives
// Unity.

using System;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class VideoPanelModelTests
    {
        private const double Close = 1e-9;
        private const double Now = 100;

        private static double Rad(double degrees)
        {
            return UnityMath.Rad(degrees);
        }

        private static double Deg(double radians)
        {
            return radians * 180 / Math.PI;
        }

        private static HudView View(double? headingDeg, CameraView camera = null, double pitchDeg = 0, double rollDeg = 0)
        {
            return new HudView
            {
                Heading = new Reading(headingDeg == null ? (double?)null : Rad(headingDeg.Value), headingDeg != null),
                Pitch = Rad(pitchDeg),
                Roll = Rad(rollDeg),
                Camera = camera,
            };
        }

        private static CameraView Gimbal(double yawDeg, double pitchDeg, bool live = true)
        {
            return new CameraView(Rad(yawDeg), Rad(pitchDeg), live);
        }

        /// <summary>A feed whose newest picture came at `at`, taken with the camera at
        /// yawDeg (from north) and pitchDeg, or with no direction when yawDeg is null.</summary>
        private static VideoPoll Feed(double? yawDeg, double pitchDeg = 0, double rollDeg = 0, string source = "sim", double fovDeg = 64, double at = Now)
        {
            var poll = new VideoPoll("http://127.0.0.1:8768");
            poll.Received(
                new VideoFrameHeader
                {
                    Session = "s",
                    Sequence = 1,
                    Source = source,
                    Width = 960,
                    Height = 540,
                    FovHRad = Rad(fovDeg),
                    Camera = yawDeg == null ? (CameraAim?)null : new CameraAim(Angles.WrapTwoPi(Rad(yawDeg.Value)), Rad(pitchDeg), Rad(rollDeg)),
                },
                at);
            return poll;
        }

        private static Orientation Unity(CameraAim aim)
        {
            aim.UnityEuler(out var x, out var y, out var z);
            return UnityMath.Euler(x, y, z);
        }

        private static void Direction(VideoPanelView panel, out double yawDeg, out double pitchDeg)
        {
            var forward = UnityMath.Rotate(Unity(panel.Aim), Vector.Forward);
            yawDeg = Deg(Math.Atan2(forward.X, forward.Z));
            pitchDeg = Deg(Math.Asin(forward.Y));
        }

        [Test]
        public void LiveVideoGoesWhereTheCameraPointedSeenFromTheCockpit()
        {
            // Flying east, the picture taken looking 120 degrees and 10 down: 30 degrees right
            // of the nose.
            var panel = VideoPanelModel.Decide(Feed(120, -10), View(90), Now, 960, 540);
            Assert.That(panel.ShowVideo, Is.True);
            Assert.That(Deg(panel.Aim.YawRad), Is.EqualTo(30).Within(1e-9));
            Assert.That(Deg(panel.Aim.PitchRad), Is.EqualTo(-10).Within(1e-9));
            Assert.That(panel.Aim.RollRad, Is.EqualTo(0));
            Direction(panel, out var yaw, out var pitch);
            Assert.That(yaw, Is.EqualTo(30).Within(1e-9));
            Assert.That(pitch, Is.EqualTo(-10).Within(1e-9));
            Assert.That(panel.Label, Is.EqualTo("SIMULATED CAMERA  ·  30° right  ·  10° down"));
            Assert.That(panel.Tone, Is.EqualTo(VideoTone.Info));
        }

        [Test]
        public void ThePlanesTurnSinceThePictureMovesThePanel()
        {
            // The picture was taken looking north. The plane has since turned to 20 degrees, so
            // north is now 20 degrees left of the nose, and that is where the picture goes.
            var panel = VideoPanelModel.Decide(Feed(0), View(20), Now, 960, 540);
            Assert.That(Deg(panel.Aim.YawRad), Is.EqualTo(-20).Within(1e-9));
            Assert.That(panel.Label, Is.EqualTo("SIMULATED CAMERA  ·  20° left"));
        }

        [TestCase(350, 10, 20)]
        [TestCase(10, 350, -20)]
        [TestCase(0, 179, 179)]
        [TestCase(270, 100, -170)]
        public void TakesTheShortWayAroundNorth(double headingDeg, double cameraDeg, double expectedDeg)
        {
            var panel = VideoPanelModel.Decide(Feed(cameraDeg), View(headingDeg), Now, 960, 540);
            Assert.That(Deg(panel.Aim.YawRad), Is.EqualTo(expectedDeg).Within(1e-9));
        }

        [Test]
        public void ACameraThatRollsWithThePlaneTiltsThePanel()
        {
            // Without a gimbal the camera looks out of the nose and rolls with the plane. The
            // panel tilts the same way, so the horizon in the picture stays level.
            var panel = VideoPanelModel.Decide(Feed(0, rollDeg: 15), View(0), Now, 960, 540);
            Assert.That(Deg(panel.Aim.RollRad), Is.EqualTo(15).Within(1e-9));
            var right = UnityMath.Rotate(Unity(panel.Aim), Vector.Right);
            Assert.That(right.Y, Is.EqualTo(-Math.Sin(Rad(15))).Within(Close), "right side down");
            var forward = UnityMath.Rotate(Unity(panel.Aim), Vector.Forward);
            Assert.That(forward.Z, Is.EqualTo(1).Within(Close), "still straight ahead");
        }

        [TestCase(64, 960, 540, 2.0, 1.125)]
        [TestCase(90, 960, 540, 3.2, 1.8)]
        [TestCase(90, 640, 480, 3.2, 2.4)]
        public void ThePanelIsAsWideAsTheCameraSees(double fovDeg, int width, int height, double widthM, double heightM)
        {
            var panel = VideoPanelModel.Decide(Feed(0, fovDeg: fovDeg), View(0), Now, width, height);
            Assert.That(panel.WidthM, Is.EqualTo(widthM).Within(0.001));
            Assert.That(panel.HeightM, Is.EqualTo(heightM).Within(0.001));
        }

        /// <summary>The label's box on a panel: it lies wholly above the picture, a gap away,
        /// starts at the picture's left edge, and is as wide as the picture.</summary>
        private static void AssertLabelJustAbove(VideoPanelView panel)
        {
            VideoPanelLayout.LabelBox(panel.WidthM, panel.HeightM, out var x, out var y, out var width, out var height);
            var pictureTop = panel.HeightM / 2;
            var bottom = y - height / 2;
            Assert.That(bottom, Is.GreaterThan(pictureTop), "the whole box is above the picture");
            Assert.That(bottom - pictureTop, Is.EqualTo(VideoPanelLayout.LabelGapM).Within(Close));
            Assert.That(height, Is.EqualTo(VideoPanelLayout.LabelHeightM));
            Assert.That(x - width / 2, Is.EqualTo(-panel.WidthM / 2).Within(Close), "it starts at the picture's left edge");
            Assert.That(width, Is.EqualTo(panel.WidthM).Within(Close), "and is as wide as the picture");
            // Close enough to read as the picture's: the whole line within 2 degrees of its
            // top edge, seen from the eyes.
            var edgeDeg = Deg(Math.Atan2(pictureTop, VideoPanelLayout.DistanceM));
            var topDeg = Deg(Math.Atan2(y + height / 2, VideoPanelLayout.DistanceM));
            Assert.That(topDeg - edgeDeg, Is.GreaterThan(0).And.LessThan(2));
        }

        // fly-video writes its own caption at the top left of its pictures, and a real camera
        // may show text of its own: the label goes outside the picture, above it, so the two
        // never cover each other.
        [TestCase(64, 960, 540)]
        [TestCase(90, 960, 540)]
        [TestCase(90, 640, 480)]
        public void TheLabelSitsJustAboveThePictureNotOnIt(double fovDeg, int width, int height)
        {
            var panel = VideoPanelModel.Decide(Feed(0, fovDeg: fovDeg), View(0), Now, width, height);
            Assert.That(panel.ShowVideo, Is.True);
            AssertLabelJustAbove(panel);
        }

        [Test]
        public void TheStandInsLabelSitsJustAboveItToo()
        {
            var panel = VideoPanelModel.Decide(null, View(90, Gimbal(30, -10)), Now, 0, 0);
            Assert.That(panel.ShowVideo, Is.False);
            AssertLabelJustAbove(panel);
        }

        [Test]
        public void TheSimulatedCamerasPanelIsTheStandInsSize()
        {
            // fly-video's simulated camera sees 64 degrees, written with 5 decimals in radians.
            var poll = Feed(0);
            poll.Latest.FovHRad = 1.11701;
            var panel = VideoPanelModel.Decide(poll, View(0), Now, 960, 540);
            Assert.That(panel.WidthM, Is.EqualTo(VideoPanelLayout.StandInWidthM).Within(0.001));
            Assert.That(panel.HeightM, Is.EqualTo(VideoPanelLayout.StandInHeightM).Within(0.001));
            Assert.That(Deg(VideoPanelLayout.StandInFovRad), Is.EqualTo(64.0).Within(0.02));
        }

        [Test]
        public void APictureWithoutADirectionGoesStraightAhead()
        {
            var panel = VideoPanelModel.Decide(Feed(null, source: "test"), View(90), Now, 960, 540);
            Assert.That(panel.ShowVideo, Is.True);
            Assert.That(panel.Aim.YawRad, Is.EqualTo(0));
            Assert.That(panel.Aim.PitchRad, Is.EqualTo(0));
            Assert.That(panel.Aim.RollRad, Is.EqualTo(0));
            Assert.That(panel.Label, Is.EqualTo("TEST PATTERN  ·  direction unknown"));
        }

        [Test]
        public void WithoutTheHeadingOnlyTheYawIsUnknown()
        {
            // Pitch and roll are from the horizon, which the cockpit shares; the yaw needs the
            // plane's heading.
            var panel = VideoPanelModel.Decide(Feed(120, -10), View(null), Now, 960, 540);
            Assert.That(panel.Aim.YawRad, Is.EqualTo(0));
            Assert.That(Deg(panel.Aim.PitchRad), Is.EqualTo(-10).Within(1e-9));
            Assert.That(panel.Label, Is.EqualTo("SIMULATED CAMERA  ·  direction unknown"));
        }

        [Test]
        public void ALatePictureStaysButTurnsGrey()
        {
            var panel = VideoPanelModel.Decide(Feed(90), View(90), Now + 0.7, 960, 540);
            Assert.That(panel.ShowVideo, Is.True);
            Assert.That(panel.Tone, Is.EqualTo(VideoTone.Stale));
            Assert.That(panel.Label, Is.EqualTo("SIMULATED CAMERA  ·  Straight ahead"));
        }

        [Test]
        public void LostVideoBringsBackTheStandInInRed()
        {
            var panel = VideoPanelModel.Decide(Feed(120, -10), View(90, Gimbal(30, -10)), Now + 2, 960, 540);
            Assert.That(panel.ShowVideo, Is.False);
            Assert.That(panel.Label, Is.EqualTo("VIDEO LOST  ·  STAND-IN VIEW  ·  camera 30° right  ·  10° down"));
            Assert.That(panel.Tone, Is.EqualTo(VideoTone.Warning));
            Assert.That(panel.WidthM, Is.EqualTo(VideoPanelLayout.StandInWidthM));
            Assert.That(panel.HeightM, Is.EqualTo(VideoPanelLayout.StandInHeightM));
        }

        [Test]
        public void BeforeAnyVideoTheStandInFollowsTheGimbal()
        {
            var poll = new VideoPoll("http://127.0.0.1:8768");
            var panel = VideoPanelModel.Decide(poll, View(90, Gimbal(30, -10)), Now, 0, 0);
            Assert.That(panel.ShowVideo, Is.False);
            Direction(panel, out var yaw, out var pitch);
            Assert.That(yaw, Is.EqualTo(30).Within(1e-9));
            Assert.That(pitch, Is.EqualTo(-10).Within(1e-9));
            Assert.That(panel.Aim.RollRad, Is.EqualTo(0), "the gimbal holds the camera level");
            Assert.That(panel.Label, Is.EqualTo("STAND-IN VIEW  ·  NO VIDEO  ·  camera 30° right  ·  10° down"));
            Assert.That(panel.Tone, Is.EqualTo(VideoTone.Info));

            var stale = VideoPanelModel.Decide(poll, View(90, Gimbal(30, -10, live: false)), Now, 0, 0);
            Assert.That(stale.Tone, Is.EqualTo(VideoTone.Stale), "the gimbal stopped reporting");

            var noFeed = VideoPanelModel.Decide(null, View(90, Gimbal(30, -10)), Now, 0, 0);
            Assert.That(noFeed.ShowVideo, Is.False);
            Assert.That(noFeed.Label, Is.EqualTo(panel.Label));
        }

        [Test]
        public void WithoutAGimbalTheStandInLooksOutOfTheNose()
        {
            // The stand-in camera rolls and pitches with the plane, and its panel too, like a
            // camera picture would.
            var panel = VideoPanelModel.Decide(null, View(200, pitchDeg: 8, rollDeg: -20), Now, 0, 0);
            Assert.That(panel.Aim.YawRad, Is.EqualTo(0).Within(Close));
            Assert.That(Deg(panel.Aim.PitchRad), Is.EqualTo(8).Within(1e-9));
            Assert.That(Deg(panel.Aim.RollRad), Is.EqualTo(-20).Within(1e-9));
            Assert.That(panel.Label, Is.EqualTo("STAND-IN VIEW  ·  NO VIDEO  ·  no gimbal, looking out of the nose"));
        }

        [Test]
        public void APictureNotYetDecodedLeavesTheStandIn()
        {
            var panel = VideoPanelModel.Decide(Feed(90), View(90, Gimbal(0, 0)), Now, 0, 0);
            Assert.That(panel.ShowVideo, Is.False);
        }

        [TestCase("sim", "SIMULATED CAMERA")]
        [TestCase("test", "TEST PATTERN")]
        [TestCase("siyi_a8", "CAMERA")]
        public void NamesTheSource(string source, string name)
        {
            Assert.That(VideoPanelModel.SourceName(source), Is.EqualTo(name));
        }

        [TestCase(1.6, 0.0, 960, 540)]
        [TestCase(1.6, 3.1416, 960, 540)]
        [TestCase(1.6, 1.0, 0, 540)]
        [TestCase(0.0, 1.0, 960, 540)]
        public void APanelNeedsASensibleSize(double distanceM, double fovRad, int width, int height)
        {
            Assert.Throws<ArgumentOutOfRangeException>(() => VideoAnchoring.PanelSize(distanceM, fovRad, width, height, out _, out _));
        }
    }
}
