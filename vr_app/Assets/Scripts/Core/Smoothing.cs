// Smooth motion between telemetry updates, the same as the cockpit display
// (ground/cockpit_display/src/smoothing.ts).
//
// The bridge sends 20 frames per second, and some values (airspeed, altitude) change only
// 10 times per second. The headset draws 72 or more frames per second, so drawing only the
// newest value would move the HUD in small steps. Instead every value glides toward the
// newest one like a critically damped spring: quick, smooth, and it stops at the target
// instead of swinging past it. The smoothing time sets how quickly it catches up.

using System;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>How a smoothed value wraps around: not at all, -pi to pi, or 0 to 2 pi.</summary>
    public enum AngleWrap
    {
        None,
        Pi,
        TwoPi,
    }

    public static class Angles
    {
        public const double TwoPi = 2 * Math.PI;

        /// <summary>Wrap an angle in radians to the range 0 up to 2 pi.</summary>
        public static double WrapTwoPi(double angle)
        {
            var a = angle % TwoPi;
            var wrapped = a < 0 ? a + TwoPi : a;
            // Rounding can land exactly on 2 pi, for example for -1e-17.
            return wrapped >= TwoPi ? 0 : wrapped;
        }

        /// <summary>Wrap an angle in radians to the range -pi up to pi.</summary>
        public static double WrapPi(double angle)
        {
            return WrapTwoPi(angle + Math.PI) - Math.PI;
        }

        /// <summary>The shortest signed turn from one angle to another: from 350° to 10° is
        /// +20°, not -340°.</summary>
        public static double Delta(double from, double to)
        {
            return WrapPi(to - from);
        }
    }

    /// <summary>Smooths one value over time. Angles take the short way around.</summary>
    public sealed class Smoother
    {
        /// <summary>Longer gaps than this (the app was paused, a slow frame) jump straight
        /// to the target.</summary>
        public const double MaxStepS = 0.25;

        private readonly double _smoothTimeS;
        private readonly AngleWrap _wrap;
        private double? _current;
        private double _velocity;

        public Smoother(double smoothTimeS, AngleWrap wrap = AngleWrap.None)
        {
            if (!(smoothTimeS > 0))
            {
                throw new ArgumentOutOfRangeException(nameof(smoothTimeS), "The smoothing time must be above 0.");
            }
            _smoothTimeS = smoothTimeS;
            _wrap = wrap;
        }

        /// <summary>The value to draw now, or null when unknown.</summary>
        public double? Value => _current;

        /// <summary>Move toward target for dtS seconds. A null target means unknown and
        /// clears the value.</summary>
        public double? Update(double? target, double dtS)
        {
            if (target == null)
            {
                _current = null;
                _velocity = 0;
                return null;
            }
            if (_current == null || dtS > MaxStepS)
            {
                _current = Wrapped(target.Value);
                _velocity = 0;
                return _current;
            }
            if (dtS <= 0)
            {
                return _current;
            }
            var current = _current.Value;
            var goal = _wrap == AngleWrap.None ? target.Value : current + Angles.Delta(current, target.Value);
            SmoothDamp(current, goal, _velocity, _smoothTimeS, dtS, out var next, out _velocity);
            _current = Wrapped(next);
            return _current;
        }

        /// <summary>
        /// One step of a critically damped spring from current toward target. smoothTimeS is
        /// roughly the time to catch up. The math is the frame rate independent approximation
        /// from Game Programming Gems 4, 1.10.
        /// </summary>
        public static void SmoothDamp(
            double current,
            double target,
            double velocity,
            double smoothTimeS,
            double dtS,
            out double next,
            out double nextVelocity)
        {
            var omega = 2 / smoothTimeS;
            var x = omega * dtS;
            var decay = 1 / (1 + x + 0.48 * x * x + 0.235 * x * x * x);
            var change = current - target;
            var temp = (velocity + omega * change) * dtS;
            nextVelocity = (velocity - omega * temp) * decay;
            next = target + (change + temp) * decay;
            var before = target - current;
            if (before != 0 && Math.Sign(before) != Math.Sign(target - next))
            {
                next = target; // it would pass the target: stop there
                nextVelocity = 0;
            }
        }

        private double Wrapped(double value)
        {
            switch (_wrap)
            {
                case AngleWrap.Pi:
                    return Angles.WrapPi(value);
                case AngleWrap.TwoPi:
                    return Angles.WrapTwoPi(value);
                default:
                    return value;
            }
        }
    }
}
