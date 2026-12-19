// The stand-in camera points where the drone's camera would: checked by turning Unity's
// forward, right and up directions with the angles the app gives Unity.

using System;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class StandInTests
    {
        private const double Close = 1e-9;

        private static double Rad(double degrees)
        {
            return UnityMath.Rad(degrees);
        }

        private static HudView View(double heading, double pitch = 0, double roll = 0, CameraView camera = null, double? altitude = null)
        {
            return new HudView
            {
                Heading = new Reading(heading, true),
                Pitch = pitch,
                Roll = roll,
                Camera = camera,
                Altitude = new Reading(altitude, altitude != null),
            };
        }

        private static Orientation Unity(CameraAim aim)
        {
            aim.UnityEuler(out var x, out var y, out var z);
            return UnityMath.Euler(x, y, z);
        }

        [Test]
        public void WithAGimbalTheCameraPointsAlongTheGimbal()
        {
            // Flying east, gimbal 30 degrees right and 20 down: looking south east and down.
            var aim = StandInCamera.Aim(View(Rad(90), pitch: Rad(8), roll: Rad(15), camera: new CameraView(Rad(30), Rad(-20), true)));
            Assert.That(aim.YawRad, Is.EqualTo(Rad(120)).Within(Close));
            Assert.That(aim.PitchRad, Is.EqualTo(Rad(-20)).Within(Close));
            Assert.That(aim.RollRad, Is.EqualTo(0), "the gimbal holds the camera level");

            var forward = UnityMath.Rotate(Unity(aim), Vector.Forward);
            Assert.That(forward.Y, Is.EqualTo(Math.Sin(Rad(-20))).Within(Close), "down 20 degrees");
            Assert.That(forward.X, Is.EqualTo(Math.Sin(Rad(120)) * Math.Cos(Rad(20))).Within(Close), "east part");
            Assert.That(forward.Z, Is.EqualTo(Math.Cos(Rad(120)) * Math.Cos(Rad(20))).Within(Close), "north part (negative: south)");
            Assert.That(UnityMath.Rotate(Unity(aim), Vector.Right).Y, Is.EqualTo(0).Within(Close), "level");
        }

        [Test]
        public void WithoutAGimbalTheCameraLooksOutOfTheNose()
        {
            // North, nose 10 degrees up, right wing 30 degrees down.
            var aim = StandInCamera.Aim(View(0, pitch: Rad(10), roll: Rad(30)));
            var rotation = Unity(aim);
            var forward = UnityMath.Rotate(rotation, Vector.Forward);
            Assert.That(forward.Y, Is.EqualTo(Math.Sin(Rad(10))).Within(Close), "nose up");
            Assert.That(forward.X, Is.EqualTo(0).Within(Close), "still north");
            // Roll comes first, then pitch tilts the wings too: the right wing tip is
            // sin(roll) * cos(pitch) below the nose's level, as in any aircraft.
            var right = UnityMath.Rotate(rotation, Vector.Right);
            Assert.That(right.Y, Is.EqualTo(-Math.Sin(Rad(30)) * Math.Cos(Rad(10))).Within(Close), "right side down");
        }

        [Test]
        public void HeadingIsClockwiseFromNorthLikeACompass()
        {
            var east = UnityMath.Rotate(Unity(StandInCamera.Aim(View(Rad(90)))), Vector.Forward);
            Assert.That(east.X, Is.EqualTo(1).Within(Close));
            var west = UnityMath.Rotate(Unity(StandInCamera.Aim(View(Rad(270)))), Vector.Forward);
            Assert.That(west.X, Is.EqualTo(-1).Within(Close));
        }

        [Test]
        public void TheGimbalTurnsThroughNorth()
        {
            var aim = StandInCamera.Aim(View(Rad(350), camera: new CameraView(Rad(20), 0, true)));
            Assert.That(aim.YawRad, Is.EqualTo(Rad(10)).Within(Close));
        }

        [Test]
        public void TheCameraStaysJustAboveTheGround()
        {
            Assert.That(StandInCamera.Height(View(0)), Is.EqualTo(StandInCamera.MinHeightM));
            Assert.That(StandInCamera.Height(View(0, altitude: -0.2)), Is.EqualTo(StandInCamera.MinHeightM));
            Assert.That(StandInCamera.Height(View(0, altitude: 25)), Is.EqualTo(25));
        }

        [Test]
        public void DeadReckoningMovesAlongTheHeading()
        {
            var position = new DeadReckoning();
            for (var i = 0; i < 10; i++)
            {
                position.Advance(10, 0, 0.1); // north at 10 m/s for 1 s
            }
            Assert.That(position.NorthM, Is.EqualTo(10).Within(1e-9));
            Assert.That(position.EastM, Is.EqualTo(0).Within(1e-9));
            position.Advance(4, Rad(90), 0.25);
            Assert.That(position.EastM, Is.EqualTo(1).Within(1e-9));
        }

        [Test]
        public void DeadReckoningSkipsUnknownsAndPauses()
        {
            var position = new DeadReckoning();
            position.Advance(null, 0, 0.1);
            position.Advance(10, null, 0.1);
            position.Advance(10, 0, Smoother.MaxStepS + 0.1);
            position.Advance(10, 0, 0);
            Assert.That(position.NorthM, Is.EqualTo(0));
            position.Advance(10, 0, 0.1);
            position.Reset();
            Assert.That(position.NorthM, Is.EqualTo(0));
        }

        [Test]
        public void TheGroundPatternMovesWithinOneTile()
        {
            var position = new DeadReckoning();
            position.Advance(10, Rad(180), 0.25); // 2.5 m south
            position.Advance(10, Rad(270), 0.25); // 2.5 m west
            position.Within(20, out var east, out var north);
            Assert.That(east, Is.EqualTo(17.5).Within(1e-9));
            Assert.That(north, Is.EqualTo(17.5).Within(1e-9));
            Assert.Throws<ArgumentOutOfRangeException>(() => position.Within(0, out _, out _));
        }
    }
}
