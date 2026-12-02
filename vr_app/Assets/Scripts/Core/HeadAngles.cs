// Where the pilot looks, from the headset's orientation (M8).
//
// The headset reports its orientation as a quaternion in Unity's coordinates: X right,
// Y up, Z forward (a left handed system), with Y straight up because the Quest tracks
// gravity. The head packet (interfaces/head.schema.json) wants two angles instead: yaw,
// left or right of straight ahead in the cockpit (positive right), and pitch, up or down
// from level (positive up). Straight ahead is the way the pilot faced when the app was
// last recentered, so the cockpit can stand any way round in the room.
//
// A quaternion is four numbers that describe a rotation without the gaps that three
// angles can have. Here it only turns the "forward" direction (0, 0, 1) into the
// direction the head faces; yaw and pitch are read from that direction.
//
// This file has no Unity dependency, so the tests run with plain .NET (Core.Tests).

using System;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>A rotation stored the way Unity stores one: x, y, z, w.</summary>
    public readonly struct Orientation
    {
        public readonly double X;
        public readonly double Y;
        public readonly double Z;
        public readonly double W;

        public Orientation(double x, double y, double z, double w)
        {
            X = x;
            Y = y;
            Z = z;
            W = w;
        }

        public static readonly Orientation Identity = new Orientation(0, 0, 0, 1);
    }

    /// <summary>Where the head points, in radians, as the head packet carries it.</summary>
    public readonly struct HeadAngles
    {
        /// <summary>Left or right of straight ahead: positive right, -pi to pi.</summary>
        public readonly double YawRad;

        /// <summary>Up or down from level: positive up, -pi/2 to pi/2.</summary>
        public readonly double PitchRad;

        public HeadAngles(double yawRad, double pitchRad)
        {
            YawRad = yawRad;
            PitchRad = pitchRad;
        }
    }

    /// <summary>Turns headset orientations into head angles relative to the cockpit.</summary>
    public sealed class HeadTracker
    {
        // Below this, the head looks straight up or down and the forward direction has no
        // left or right part, so the yaw comes from the top of the head instead.
        private const double Vertical = 1e-6;

        private double _referenceYaw;

        /// <summary>The way the pilot faces now becomes straight ahead.</summary>
        /// <returns>false if the orientation is not usable, and nothing changes.</returns>
        public bool Recenter(Orientation head)
        {
            if (!TryAbsolute(head, out var yaw, out _))
            {
                return false;
            }
            _referenceYaw = yaw;
            return true;
        }

        /// <summary>Head angles relative to straight ahead in the cockpit.</summary>
        /// <returns>false if the orientation is not usable (not finite, or zero length),
        /// for example when the headset lost tracking.</returns>
        public bool TryAngles(Orientation head, out HeadAngles angles)
        {
            if (!TryAbsolute(head, out var yaw, out var pitch))
            {
                angles = default;
                return false;
            }
            // The same angle from -pi to pi, so looking just past behind is a small turn
            // the short way, not a jump.
            var relative = Math.IEEERemainder(yaw - _referenceYaw, 2 * Math.PI);
            angles = new HeadAngles(relative, pitch);
            return true;
        }

        /// <summary>Yaw from the room's forward (+Z) and pitch from level, in radians.</summary>
        private static bool TryAbsolute(Orientation q, out double yaw, out double pitch)
        {
            yaw = 0;
            pitch = 0;
            var length = Math.Sqrt(q.X * q.X + q.Y * q.Y + q.Z * q.Z + q.W * q.W);
            if (!IsFinite(length) || length < 1e-9)
            {
                return false;
            }
            var x = q.X / length;
            var y = q.Y / length;
            var z = q.Z / length;
            var w = q.W / length;

            // The head's forward direction: (0, 0, 1) turned by the quaternion.
            var forwardX = 2 * (x * z + w * y);
            var forwardY = 2 * (y * z - w * x);
            var forwardZ = 1 - 2 * (x * x + y * y);
            var horizontal = Math.Sqrt(forwardX * forwardX + forwardZ * forwardZ);
            pitch = Math.Atan2(forwardY, horizontal);
            if (horizontal > Vertical)
            {
                yaw = Math.Atan2(forwardX, forwardZ);
                return true;
            }
            // Looking straight down, the top of the head points the way the pilot faces;
            // looking straight up, it points the other way.
            var upX = 2 * (x * y - w * z);
            var upZ = 2 * (y * z + w * x);
            var sign = forwardY < 0 ? 1.0 : -1.0;
            yaw = Math.Atan2(sign * upX, sign * upZ);
            return true;
        }

        private static bool IsFinite(double value)
        {
            return !double.IsNaN(value) && !double.IsInfinity(value);
        }
    }
}
