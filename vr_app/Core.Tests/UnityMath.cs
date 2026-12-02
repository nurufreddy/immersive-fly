// Rotations computed the way Unity computes them, so the tests can check where things point
// without Unity: Y up, Z forward, X right (left handed).

using System;

namespace ImmersiveFly.Vr.Core.Tests
{
    internal readonly struct Vector
    {
        public readonly double X;
        public readonly double Y;
        public readonly double Z;

        public Vector(double x, double y, double z)
        {
            X = x;
            Y = y;
            Z = z;
        }

        public static readonly Vector Forward = new Vector(0, 0, 1);
        public static readonly Vector Right = new Vector(1, 0, 0);
        public static readonly Vector Up = new Vector(0, 1, 0);
    }

    internal static class UnityMath
    {
        /// <summary>Like Unity's Quaternion.Euler(x, y, z): turn z degrees around Z, then x
        /// around X, then y around Y.</summary>
        public static Orientation Euler(double x, double y, double z)
        {
            return Multiply(Multiply(Axis(0, 1, 0, y), Axis(1, 0, 0, x)), Axis(0, 0, 1, z));
        }

        public static Orientation Multiply(Orientation a, Orientation b)
        {
            return new Orientation(
                a.W * b.X + a.X * b.W + a.Y * b.Z - a.Z * b.Y,
                a.W * b.Y - a.X * b.Z + a.Y * b.W + a.Z * b.X,
                a.W * b.Z + a.X * b.Y - a.Y * b.X + a.Z * b.W,
                a.W * b.W - a.X * b.X - a.Y * b.Y - a.Z * b.Z);
        }

        /// <summary>Like Unity's quaternion * vector.</summary>
        public static Vector Rotate(Orientation q, Vector v)
        {
            // v' = q v q*, written out.
            var tx = 2 * (q.Y * v.Z - q.Z * v.Y);
            var ty = 2 * (q.Z * v.X - q.X * v.Z);
            var tz = 2 * (q.X * v.Y - q.Y * v.X);
            return new Vector(
                v.X + q.W * tx + (q.Y * tz - q.Z * ty),
                v.Y + q.W * ty + (q.Z * tx - q.X * tz),
                v.Z + q.W * tz + (q.X * ty - q.Y * tx));
        }

        public static double Rad(double degrees)
        {
            return degrees * Math.PI / 180;
        }

        private static Orientation Axis(double ax, double ay, double az, double degrees)
        {
            var half = degrees * Math.PI / 360;
            var s = Math.Sin(half);
            return new Orientation(ax * s, ay * s, az * s, Math.Cos(half));
        }
    }
}
