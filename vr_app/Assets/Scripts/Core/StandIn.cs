// The stand-in for the drone's camera video (M8), until the drone has a camera.
//
// The app draws a simple world (a ground grid and the sky) as the drone's camera would see
// it, from the telemetry: the height, the speed over the ground, and where the camera points.
// With a gimbal the picture follows the gimbal, so in SITL turning your head turns the
// picture through the whole loop: head packets to the bridge, the bridge to ArduPilot's
// simulated gimbal, and the gimbal's angles back in the telemetry. It shows how long that
// loop takes, before any real camera exists.
//
// Directions: telemetry angles are clockwise from north (yaw), up from the horizon (pitch)
// and right side down (roll). In Unity, Y is up, Z is north and X is east.

using System;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>Where the stand-in camera points, in radians.</summary>
    public readonly struct CameraAim
    {
        /// <summary>Clockwise from north.</summary>
        public readonly double YawRad;

        /// <summary>Up from the horizon.</summary>
        public readonly double PitchRad;

        /// <summary>Right side down.</summary>
        public readonly double RollRad;

        public CameraAim(double yawRad, double pitchRad, double rollRad)
        {
            YawRad = yawRad;
            PitchRad = pitchRad;
            RollRad = rollRad;
        }

        /// <summary>The same rotation as Unity Euler angles in degrees, for
        /// Quaternion.Euler(x, y, z). Unity turns z (roll) first, then x (pitch), then y
        /// (yaw), the same order as aircraft angles. A positive x tilts the view down and a
        /// positive z lifts the right side, so both change sign.</summary>
        public void UnityEuler(out double x, out double y, out double z)
        {
            x = -Format.Degrees(PitchRad);
            y = Format.Degrees(YawRad);
            z = -Format.Degrees(RollRad);
        }
    }

    public static class StandInCamera
    {
        /// <summary>The camera's height above the ground when the drone is on it (or the
        /// altitude reads a little below it).</summary>
        public const double MinHeightM = 0.3;

        /// <summary>
        /// Where the camera points. With a gimbal: along the gimbal, its yaw from the nose and
        /// its pitch from the horizon, held level like the real one. Without: straight out of
        /// the nose, with the drone's own roll and pitch.
        /// </summary>
        public static CameraAim Aim(HudView view)
        {
            var heading = view.Heading.Value ?? 0;
            if (view.Camera != null)
            {
                return new CameraAim(Angles.WrapTwoPi(heading + view.Camera.Yaw), view.Camera.Pitch, 0);
            }
            return new CameraAim(heading, view.Pitch, view.Roll);
        }

        /// <summary>The camera's height above the ground, in meters.</summary>
        public static double Height(HudView view)
        {
            return Math.Max(MinHeightM, view.Altitude.Value ?? 0);
        }
    }

    /// <summary>
    /// Where the drone has gone, from its ground speed and heading. The telemetry has no
    /// position, and the heading is not the track over the ground (wind blows the drone
    /// sideways), so this is only good enough to move the stand-in picture.
    /// </summary>
    public sealed class DeadReckoning
    {
        public double NorthM { get; private set; }
        public double EastM { get; private set; }

        /// <summary>Move for dtS seconds. Unknown values, and gaps longer than a quarter
        /// second (the app was paused), move nothing.</summary>
        public void Advance(double? groundspeedMS, double? headingRad, double dtS)
        {
            if (groundspeedMS == null || headingRad == null || !(dtS > 0) || dtS > Smoother.MaxStepS)
            {
                return;
            }
            NorthM += groundspeedMS.Value * Math.Cos(headingRad.Value) * dtS;
            EastM += groundspeedMS.Value * Math.Sin(headingRad.Value) * dtS;
        }

        public void Reset()
        {
            NorthM = 0;
            EastM = 0;
        }

        /// <summary>
        /// The position within one tile of a repeating ground pattern, 0 up to tileM. The
        /// ground stays under the camera and only its pattern moves, so the numbers Unity
        /// draws with stay small however far the drone flies.
        /// </summary>
        public void Within(double tileM, out double eastM, out double northM)
        {
            if (!(tileM > 0))
            {
                throw new ArgumentOutOfRangeException(nameof(tileM), "A tile is larger than 0.");
            }
            eastM = Wrap(EastM, tileM);
            northM = Wrap(NorthM, tileM);
        }

        private static double Wrap(double value, double tile)
        {
            var wrapped = value % tile;
            if (wrapped < 0)
            {
                wrapped += tile;
            }
            return wrapped >= tile ? 0 : wrapped;
        }
    }
}
