// How the app gets fly-video's camera pictures (ground/video, docs/video.md), without Unity:
// which address to ask next, and whether the video is live. The Unity side (App/VideoFeed.cs)
// makes the HTTP requests and tells this class what came back.
//
// Long polling: the app asks for "the next picture after number N", and fly-video answers as
// soon as it has one, or after a wait of 2 s with 204 No Content. Either way the app asks
// again at once. One request at a time, each answered with the newest picture, so a slow
// moment skips pictures instead of building up a queue of old ones. After a failure
// (fly-video not running, the Wi-Fi dropped) the app waits a second before it asks again.

using System;
using System.Globalization;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>Timing for the camera pictures.</summary>
    public static class VideoSettings
    {
        /// <summary>fly-video waits this long for a new picture before it answers 204.</summary>
        public const double WaitS = 2;

        /// <summary>A request with no answer after this long is given up: the wait, plus 3 s
        /// for the network.</summary>
        public const int TimeoutS = 5;

        /// <summary>After a failed request, ask again after this long.</summary>
        public const double RetryDelayS = 1;

        /// <summary>fly-video makes 30 pictures per second. With no new picture for this
        /// long, the picture's label turns grey.</summary>
        public const double LateAfterS = 0.5;

        /// <summary>With no new picture for this long, the video counts as lost and the
        /// stand-in picture comes back.</summary>
        public const double LostAfterS = 1.5;
    }

    public enum VideoState
    {
        /// <summary>No picture has come since the app started.</summary>
        Waiting,

        /// <summary>Pictures are coming.</summary>
        Live,

        /// <summary>The newest picture is older than LateAfterS. It is still shown.</summary>
        Late,

        /// <summary>No new picture for LostAfterS. The stand-in picture is shown again.</summary>
        Lost,
    }

    public sealed class VideoPoll
    {
        private double _latestAtS;

        /// <param name="baseUrl">fly-video, for example http://192.168.1.189:8768.</param>
        public VideoPoll(string baseUrl)
        {
            if (!Uri.TryCreate(baseUrl, UriKind.Absolute, out var uri) || uri.Scheme != "http")
            {
                throw new ArgumentException("fly-video's address must start with http://.", nameof(baseUrl));
            }
            BaseUrl = baseUrl.TrimEnd('/');
        }

        public string BaseUrl { get; }

        /// <summary>The newest picture's header, or null before the first.</summary>
        public VideoFrameHeader Latest { get; private set; }

        /// <summary>Why the last request did not bring a picture, for the log. null once a
        /// picture comes.</summary>
        public string Problem { get; private set; }

        /// <summary>Pictures received so far.</summary>
        public long Pictures { get; private set; }

        /// <summary>Requests that failed so far.</summary>
        public long Failures { get; private set; }

        /// <summary>The address to ask next: the first picture there is, then the next one
        /// after the newest the app has, for example
        /// http://192.168.1.189:8768/frame.jpg?after=183&amp;session=3f784d863134daf0&amp;wait=2.
        /// When fly-video restarted since, it ignores the old number and answers with its
        /// newest picture.</summary>
        public string NextUrl
        {
            get
            {
                var wait = "wait=" + VideoSettings.WaitS.ToString(CultureInfo.InvariantCulture);
                var latest = Latest;
                if (latest == null)
                {
                    return BaseUrl + "/frame.jpg?" + wait;
                }
                return BaseUrl + "/frame.jpg?after=" + latest.Sequence.ToString(CultureInfo.InvariantCulture)
                    + "&session=" + Uri.EscapeDataString(latest.Session) + "&" + wait;
            }
        }

        /// <summary>A picture came, with this header.</summary>
        public void Received(VideoFrameHeader header, double nowS)
        {
            Latest = header ?? throw new ArgumentNullException(nameof(header));
            _latestAtS = nowS;
            Pictures += 1;
            Problem = null;
        }

        /// <summary>fly-video answered 204: no new picture within the wait. Ask again at once.</summary>
        public void NoPicture()
        {
            Problem = "fly-video made no picture for " + Format.Duration(VideoSettings.WaitS) + ".";
        }

        /// <summary>The request failed. Returns how long to wait before asking again.</summary>
        public double Failed(string problem)
        {
            Failures += 1;
            Problem = string.IsNullOrEmpty(problem) ? "The request failed." : problem;
            return VideoSettings.RetryDelayS;
        }

        public VideoState State(double nowS)
        {
            if (Latest == null)
            {
                return VideoState.Waiting;
            }
            var age = nowS - _latestAtS;
            if (age < VideoSettings.LateAfterS)
            {
                return VideoState.Live;
            }
            return age < VideoSettings.LostAfterS ? VideoState.Late : VideoState.Lost;
        }

        /// <summary>Seconds since the newest picture came, or null before the first.</summary>
        public double? AgeS(double nowS)
        {
            return Latest == null ? (double?)null : nowS - _latestAtS;
        }
    }
}
