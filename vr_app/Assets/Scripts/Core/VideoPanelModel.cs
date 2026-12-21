// What the video panel shows, where, and how big (App/VideoPanel.cs draws it), decided here
// without Unity so it is tested: fly-video's camera picture, placed where the camera pointed
// when it was taken (display anchoring, docs/video.md), or the stand-in picture when there is
// no video.
//
// Directions are seen from the cockpit, which turns with the plane: straight ahead is the
// nose, level with the horizon.

using System;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>Where the panel sits in the cockpit.</summary>
    public static class VideoPanelLayout
    {
        /// <summary>From the pilot's eyes to the panel.</summary>
        public const double DistanceM = 1.6;

        /// <summary>The panel for the stand-in picture: 2 m wide, 16 by 9.</summary>
        public const double StandInWidthM = 2.0;

        public const double StandInHeightM = 1.125;

        /// <summary>How wide the stand-in panel looks from the eyes (64 degrees). The stand-in
        /// camera sees this wide, so the stand-in picture shows things at their real size.</summary>
        public static double StandInFovRad => 2 * Math.Atan(StandInWidthM / 2 / DistanceM);

        /// <summary>The label's box (VideoPanelView.Label): one line of text, 4 cm tall.</summary>
        public const double LabelHeightM = 0.04;

        /// <summary>From the picture's top edge to the bottom of the label's box.</summary>
        public const double LabelGapM = 0.01;

        /// <summary>
        /// Where the label goes on a panel widthM by heightM: just above the picture, outside
        /// it, starting at its left edge. The picture can carry text of its own (fly-video's
        /// caption at its top left, a real camera's on-screen display), and the label must
        /// never cover it. Below the panel there is no room: the instruments start there.
        /// Gives the box's center, from the panel's center (x right, y up), and its size.
        /// </summary>
        public static void LabelBox(double widthM, double heightM, out double centerXM, out double centerYM, out double boxWidthM, out double boxHeightM)
        {
            centerXM = 0;
            centerYM = heightM / 2 + LabelGapM + LabelHeightM / 2;
            boxWidthM = widthM;
            boxHeightM = LabelHeightM;
        }
    }

    public static class VideoAnchoring
    {
        /// <summary>
        /// Where a picture goes in the cockpit, when the camera pointed at `camera` as it was
        /// taken (yaw clockwise from north). The cockpit turns with the plane, so the nose is
        /// the plane's heading now: a picture taken looking east, with the plane now flying
        /// north, goes 90 degrees to the right. Returns the same angles, with the yaw from the
        /// nose: positive right, -pi to pi.
        /// </summary>
        public static CameraAim FromNose(CameraAim camera, double headingRad)
        {
            return new CameraAim(Angles.WrapPi(camera.YawRad - headingRad), camera.PitchRad, camera.RollRad);
        }

        /// <summary>How big the panel must be at distanceM to take up fovHRad of the pilot's
        /// view, in the picture's shape (widthPx by heightPx). Things in the picture then look
        /// their real size, in their real direction.</summary>
        public static void PanelSize(double distanceM, double fovHRad, int widthPx, int heightPx, out double widthM, out double heightM)
        {
            if (!(distanceM > 0) || !(fovHRad > 0) || !(fovHRad < Math.PI) || widthPx < 1 || heightPx < 1)
            {
                throw new ArgumentOutOfRangeException(nameof(fovHRad), "A panel needs a distance, an angle between 0 and pi, and a size in pixels.");
            }
            widthM = 2 * distanceM * Math.Tan(fovHRad / 2);
            heightM = widthM * heightPx / widthPx;
        }
    }

    /// <summary>The label's color: information (cyan), stale (grey), warning (red).</summary>
    public enum VideoTone
    {
        Info,
        Stale,
        Warning,
    }

    /// <summary>What the video panel shows this frame, decided.</summary>
    public sealed class VideoPanelView
    {
        /// <summary>true: fly-video's picture. false: the stand-in picture.</summary>
        public bool ShowVideo;

        /// <summary>Where the panel points, from the nose: yaw positive right, pitch up from
        /// the horizon, roll right side down.</summary>
        public CameraAim Aim;

        public double WidthM;
        public double HeightM;

        /// <summary>The line just above the panel, at its left edge (VideoPanelLayout.LabelBox):
        /// what the picture is, and where the camera points.</summary>
        public string Label;

        public VideoTone Tone;
    }

    public static class VideoPanelModel
    {
        private const string Dot = "  ·  ";

        /// <summary>
        /// The panel for this frame. With live video: the newest picture, where the camera
        /// pointed when it was taken, as wide as the camera sees. Without (no picture yet, or
        /// none for LostAfterS): the stand-in picture, where the gimbal points now.
        /// </summary>
        /// <param name="poll">The video feed, or null when the app has none.</param>
        /// <param name="view">What the HUD shows: the plane's heading and the gimbal.</param>
        /// <param name="pictureWidth">The newest picture's size in pixels, as decoded.</param>
        public static VideoPanelView Decide(VideoPoll poll, HudView view, double nowS, int pictureWidth, int pictureHeight)
        {
            var state = poll == null ? VideoState.Waiting : poll.State(nowS);
            var header = poll?.Latest;
            if ((state == VideoState.Live || state == VideoState.Late) && header != null && pictureWidth > 0 && pictureHeight > 0)
            {
                return Video(header, state, view, pictureWidth, pictureHeight);
            }
            return StandIn(state, view);
        }

        /// <summary>The label's name for a picture source.</summary>
        public static string SourceName(string source)
        {
            switch (source)
            {
                case "sim":
                    return "SIMULATED CAMERA";
                case "test":
                    return "TEST PATTERN";
                default:
                    return "CAMERA";
            }
        }

        private static VideoPanelView Video(VideoFrameHeader header, VideoState state, HudView view, int width, int height)
        {
            var heading = view.Heading.Value;
            CameraAim aim;
            string where;
            if (header.Camera != null && heading != null)
            {
                aim = VideoAnchoring.FromNose(header.Camera.Value, heading.Value);
                where = Format.CameraText(aim.YawRad, aim.PitchRad);
            }
            else
            {
                // Without the camera's direction, or without the plane's heading to turn it
                // into a direction in the cockpit: straight ahead, level with the horizon if
                // the picture says how.
                aim = header.Camera != null ? new CameraAim(0, header.Camera.Value.PitchRad, header.Camera.Value.RollRad) : new CameraAim(0, 0, 0);
                where = "direction unknown";
            }
            VideoAnchoring.PanelSize(VideoPanelLayout.DistanceM, header.FovHRad, width, height, out var widthM, out var heightM);
            return new VideoPanelView
            {
                ShowVideo = true,
                Aim = aim,
                WidthM = widthM,
                HeightM = heightM,
                Label = SourceName(header.Source) + Dot + where,
                Tone = state == VideoState.Live ? VideoTone.Info : VideoTone.Stale,
            };
        }

        private static VideoPanelView StandIn(VideoState state, HudView view)
        {
            // The stand-in camera points like the drone's camera (StandInCamera.Aim), so its
            // picture goes there the same way: along the gimbal, or with the plane's pitch and
            // roll when the camera looks out of the nose.
            var heading = view.Heading.Value ?? 0;
            var aim = VideoAnchoring.FromNose(StandInCamera.Aim(view), heading);
            var camera = view.Camera;
            var where = camera == null ? "no gimbal, looking out of the nose" : "camera " + Format.CameraText(camera.Yaw, camera.Pitch);
            var lost = state == VideoState.Lost;
            return new VideoPanelView
            {
                ShowVideo = false,
                Aim = aim,
                WidthM = VideoPanelLayout.StandInWidthM,
                HeightM = VideoPanelLayout.StandInHeightM,
                Label = (lost ? "VIDEO LOST" + Dot + "STAND-IN VIEW" : "STAND-IN VIEW" + Dot + "NO VIDEO") + Dot + where,
                Tone = lost ? VideoTone.Warning : (camera == null || camera.Live ? VideoTone.Info : VideoTone.Stale),
            };
        }
    }
}
