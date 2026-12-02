// Head angles from headset orientations, built the way Unity builds them.

using System;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class HeadAnglesTests
    {
        private const double Tolerance = 1e-9;

        /// <summary>Like Unity's Quaternion.Euler(x, y, z): turn z degrees around Z, then x
        /// around X, then y around Y. Positive y turns right, negative x looks up.</summary>
        private static Orientation Euler(double x, double y, double z)
        {
            var qx = Axis(1, 0, 0, x);
            var qy = Axis(0, 1, 0, y);
            var qz = Axis(0, 0, 1, z);
            return Multiply(Multiply(qy, qx), qz);
        }

        private static Orientation Axis(double ax, double ay, double az, double degrees)
        {
            var half = degrees * Math.PI / 360;
            var s = Math.Sin(half);
            return new Orientation(ax * s, ay * s, az * s, Math.Cos(half));
        }

        private static Orientation Multiply(Orientation a, Orientation b)
        {
            return new Orientation(
                a.W * b.X + a.X * b.W + a.Y * b.Z - a.Z * b.Y,
                a.W * b.Y - a.X * b.Z + a.Y * b.W + a.Z * b.X,
                a.W * b.Z + a.X * b.Y - a.Y * b.X + a.Z * b.W,
                a.W * b.W - a.X * b.X - a.Y * b.Y - a.Z * b.Z);
        }

        private static double Deg(double radians)
        {
            return radians * 180 / Math.PI;
        }

        private static HeadAngles Angles(HeadTracker tracker, Orientation head)
        {
            Assert.That(tracker.TryAngles(head, out var angles), Is.True);
            return angles;
        }

        [Test]
        public void StraightAheadIsZero()
        {
            var angles = Angles(new HeadTracker(), Orientation.Identity);
            Assert.That(angles.YawRad, Is.EqualTo(0).Within(Tolerance));
            Assert.That(angles.PitchRad, Is.EqualTo(0).Within(Tolerance));
        }

        [TestCase(35, 20)]
        [TestCase(-35, -20)]
        [TestCase(120, 45)]
        [TestCase(-179, -80)]
        public void TurningAndLookingUpOrDown(double yaw, double pitch)
        {
            // Unity: positive y turns right; negative x looks up.
            var angles = Angles(new HeadTracker(), Euler(-pitch, yaw, 0));
            Assert.That(Deg(angles.YawRad), Is.EqualTo(yaw).Within(1e-6));
            Assert.That(Deg(angles.PitchRad), Is.EqualTo(pitch).Within(1e-6));
        }

        [Test]
        public void TiltingTheHeadSidewaysChangesNothing()
        {
            var angles = Angles(new HeadTracker(), Euler(-20, 35, 25));
            Assert.That(Deg(angles.YawRad), Is.EqualTo(35).Within(1e-6));
            Assert.That(Deg(angles.PitchRad), Is.EqualTo(20).Within(1e-6));
        }

        [Test]
        public void RecenteringMakesTheWayThePilotFacesStraightAhead()
        {
            var tracker = new HeadTracker();
            Assert.That(tracker.Recenter(Euler(-5, 90, 0)), Is.True); // the cockpit faces the room's right
            var angles = Angles(tracker, Euler(-10, 100, 0));
            Assert.That(Deg(angles.YawRad), Is.EqualTo(10).Within(1e-6));
            Assert.That(Deg(angles.PitchRad), Is.EqualTo(10).Within(1e-6)); // pitch stays from level
        }

        [Test]
        public void LookingAcrossBehindTurnsTheShortWay()
        {
            var tracker = new HeadTracker();
            tracker.Recenter(Euler(0, 170, 0));
            Assert.That(Deg(Angles(tracker, Euler(0, -170, 0)).YawRad), Is.EqualTo(20).Within(1e-6));
            Assert.That(Deg(Angles(tracker, Euler(0, 160, 0)).YawRad), Is.EqualTo(-10).Within(1e-6));
        }

        [TestCase(90, -90)]
        [TestCase(-90, 90)]
        public void StraightDownOrUpKeepsTheWayThePilotFaces(double x, double pitch)
        {
            var angles = Angles(new HeadTracker(), Euler(x, 30, 0));
            Assert.That(Deg(angles.YawRad), Is.EqualTo(30).Within(1e-6));
            Assert.That(Deg(angles.PitchRad), Is.EqualTo(pitch).Within(1e-6));
        }

        [Test]
        public void AQuaternionThatIsNotUnitLengthGivesTheSameAngles()
        {
            var q = Euler(-20, 35, 0);
            var scaled = new Orientation(q.X * 3, q.Y * 3, q.Z * 3, q.W * 3);
            var tracker = new HeadTracker();
            Assert.That(Angles(tracker, scaled).YawRad, Is.EqualTo(Angles(tracker, q).YawRad).Within(Tolerance));
        }

        [Test]
        public void AnOrientationThatIsNotUsableIsRefused()
        {
            var tracker = new HeadTracker();
            Assert.That(tracker.TryAngles(new Orientation(0, 0, 0, 0), out _), Is.False);
            Assert.That(tracker.TryAngles(new Orientation(double.NaN, 0, 0, 1), out _), Is.False);
            Assert.That(tracker.TryAngles(new Orientation(0, double.PositiveInfinity, 0, 1), out _), Is.False);
            // A refused recenter keeps the old straight ahead.
            tracker.Recenter(Euler(0, 40, 0));
            Assert.That(tracker.Recenter(new Orientation(0, 0, 0, 0)), Is.False);
            Assert.That(Deg(Angles(tracker, Euler(0, 40, 0)).YawRad), Is.EqualTo(0).Within(1e-6));
        }
    }
}
