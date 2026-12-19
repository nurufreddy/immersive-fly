// Smooth motion, the same cases as the cockpit display
// (ground/cockpit_display/tests/smoothing.test.ts).

using System;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class SmoothingTests
    {
        private const double Close = 1e-9;

        private static double Deg(double degrees)
        {
            return UnityMath.Rad(degrees);
        }

        [Test]
        public void WrapsToZeroUpToTwoPi()
        {
            Assert.That(Angles.WrapTwoPi(0), Is.EqualTo(0));
            Assert.That(Angles.WrapTwoPi(Angles.TwoPi), Is.EqualTo(0));
            Assert.That(Angles.WrapTwoPi(-Math.PI / 2), Is.EqualTo(3 * Math.PI / 2).Within(Close));
            Assert.That(Angles.WrapTwoPi(7), Is.EqualTo(7 - Angles.TwoPi).Within(Close));
            // Rounding would give exactly 2 pi here without the guard.
            Assert.That(Angles.WrapTwoPi(-1e-17), Is.EqualTo(0));
        }

        [Test]
        public void WrapsToMinusPiUpToPi()
        {
            Assert.That(Angles.WrapPi(Deg(270)), Is.EqualTo(Deg(-90)).Within(Close));
            Assert.That(Angles.WrapPi(Deg(-270)), Is.EqualTo(Deg(90)).Within(Close));
            Assert.That(Angles.WrapPi(Deg(10)), Is.EqualTo(Deg(10)).Within(Close));
        }

        [Test]
        public void FindsTheShortWayAround()
        {
            Assert.That(Angles.Delta(Deg(350), Deg(10)), Is.EqualTo(Deg(20)).Within(Close));
            Assert.That(Angles.Delta(Deg(10), Deg(350)), Is.EqualTo(Deg(-20)).Within(Close));
            Assert.That(Angles.Delta(Deg(90), Deg(100)), Is.EqualTo(Deg(10)).Within(Close));
        }

        private static double Settle(int steps, double dt, double target)
        {
            double value = 0;
            double velocity = 0;
            for (var i = 0; i < steps; i++)
            {
                Smoother.SmoothDamp(value, target, velocity, 0.12, dt, out value, out velocity);
            }
            return value;
        }

        [Test]
        public void MovesTowardTheTargetAndNeverPassesIt()
        {
            double value = 0;
            double velocity = 0;
            double previous = 0;
            for (var i = 0; i < 120; i++)
            {
                Smoother.SmoothDamp(value, 10, velocity, 0.12, 1.0 / 60, out value, out velocity);
                Assert.That(value, Is.GreaterThanOrEqualTo(previous));
                Assert.That(value, Is.LessThanOrEqualTo(10));
                previous = value;
            }
            Assert.That(value, Is.EqualTo(10).Within(0.005));
        }

        [Test]
        public void GivesTheSameMotionAt72And120FramesPerSecond()
        {
            var at72 = Settle(18, 1.0 / 72, 10); // 0.25 s
            var at120 = Settle(30, 1.0 / 120, 10); // 0.25 s
            Assert.That(at72, Is.GreaterThan(5));
            Assert.That(Math.Abs(at72 - at120), Is.LessThan(0.1));
        }

        [Test]
        public void JumpsToTheFirstValueThenGlides()
        {
            var s = new Smoother(0.12);
            Assert.That(s.Update(5, 1.0 / 60), Is.EqualTo(5));
            var next = s.Update(15, 1.0 / 60) ?? 0;
            Assert.That(next, Is.GreaterThan(5));
            Assert.That(next, Is.LessThan(15));
        }

        [Test]
        public void ClearsOnUnknownAndJumpsAgainAfter()
        {
            var s = new Smoother(0.12);
            s.Update(5, 0.016);
            Assert.That(s.Update(null, 0.016), Is.Null);
            Assert.That(s.Value, Is.Null);
            Assert.That(s.Update(42, 0.016), Is.EqualTo(42));
        }

        [Test]
        public void JumpsAfterALongPauseSuchAsTheHeadsetComingOff()
        {
            var s = new Smoother(0.12);
            s.Update(0, 0.016);
            Assert.That(s.Update(100, Smoother.MaxStepS + 0.01), Is.EqualTo(100));
        }

        [Test]
        public void DoesNotMoveWhenNoTimePassed()
        {
            var s = new Smoother(0.12);
            s.Update(1, 0.016);
            Assert.That(s.Update(9, 0), Is.EqualTo(1));
        }

        [Test]
        public void TurnsThroughNorthNotTheLongWayRound()
        {
            var s = new Smoother(0.09, AngleWrap.TwoPi);
            s.Update(Deg(355), 0.016);
            for (var i = 0; i < 60; i++)
            {
                var value = s.Update(Deg(5), 1.0 / 60) ?? 0;
                Assert.That(value >= Deg(354) || value <= Deg(6), Is.True, $"{value}");
            }
            Assert.That(s.Value, Is.EqualTo(Deg(5)).Within(0.0005));
        }

        [Test]
        public void KeepsRollInTheRangeMinusPiUpToPi()
        {
            var s = new Smoother(0.06, AngleWrap.Pi);
            s.Update(Deg(179), 0.016);
            for (var i = 0; i < 30; i++)
            {
                var value = s.Update(Deg(-179), 1.0 / 60) ?? 0;
                Assert.That(value, Is.GreaterThanOrEqualTo(-Math.PI));
                Assert.That(value, Is.LessThan(Math.PI));
            }
        }

        [Test]
        public void RefusesASmoothingTimeOfZero()
        {
            Assert.Throws<ArgumentOutOfRangeException>(() => new Smoother(0));
        }
    }
}
