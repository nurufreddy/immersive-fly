// The header that comes with each camera picture from fly-video (ground/video), version 1.
// interfaces/video.schema.json is the contract. fly-video sends it as compact JSON in the
// HTTP header X-Fly-Frame of each picture (GET /frame.jpg on port 8768). It says which
// picture it is and where the camera pointed when it was taken, so the app can place the
// picture there (display anchoring, docs/video.md).
//
// Like the telemetry reader, it refuses a header without a required part or with a wrong
// type. It is a little more lenient than the schema, so a small change in fly-video does not
// blank the picture: unknown keys are ignored, and any source name is accepted (the real
// camera will be a new one). The numbers the app computes with are checked: the size and the
// field of view must make a panel, and the angles must be finite.

using System;
using System.Globalization;
using System.IO;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>One picture's header. Angles in radians.</summary>
    public sealed class VideoFrameHeader
    {
        /// <summary>A random ID for one run of fly-video. A new run counts from 1 again.</summary>
        public string Session;

        /// <summary>The picture's number within the session.</summary>
        public long Sequence;

        /// <summary>When the picture was taken, by the ground PC's clock (seconds since 1970).</summary>
        public double TimeUnixS;

        /// <summary>"sim" (the simulated camera), "test" (a test pattern), or the real camera later.</summary>
        public string Source;

        public int Width;
        public int Height;

        /// <summary>How wide the picture is: the camera's horizontal field of view.</summary>
        public double FovHRad;

        /// <summary>Where the camera pointed when the picture was taken: yaw clockwise from
        /// north (0 up to 2 pi), pitch up from the horizon, roll right side down. null when that
        /// is not known (the test pattern, or the simulated camera without telemetry).</summary>
        public CameraAim? Camera;

        /// <summary>The time of the telemetry frame the camera direction comes from, or null.</summary>
        public double? TelemetryTimeUnixS;
    }

    public static class VideoFrameReader
    {
        public const int HeaderVersion = 1;

        /// <summary>The HTTP header that carries the picture's header.</summary>
        public const string HttpHeader = "X-Fly-Frame";

        /// <summary>Read one picture's header (the text of X-Fly-Frame).</summary>
        /// <returns>false with a reason in `error` when it is not a usable header.</returns>
        public static bool TryParse(string text, out VideoFrameHeader header, out string error)
        {
            header = null;
            if (string.IsNullOrEmpty(text))
            {
                error = "the picture came without an " + HttpHeader + " header";
                return false;
            }
            JToken data;
            try
            {
                using (var reader = new JsonTextReader(new StringReader(text)))
                {
                    reader.DateParseHandling = DateParseHandling.None;
                    reader.FloatParseHandling = FloatParseHandling.Double;
                    data = JToken.ReadFrom(reader);
                }
            }
            catch (JsonException)
            {
                error = "the header is not JSON";
                return false;
            }
            error = Check(data, out header);
            return error == null;
        }

        private static string Check(JToken data, out VideoFrameHeader header)
        {
            header = null;
            if (!(data is JObject root))
            {
                return "the header is not a JSON object";
            }
            if (!IsText(root["type"], "video_frame"))
            {
                return "type is not \"video_frame\"";
            }
            if (!TryNumber(root["version"], out var version) || version != HeaderVersion)
            {
                return "version is " + Describe(root["version"]) + ", this app reads version "
                    + HeaderVersion.ToString(CultureInfo.InvariantCulture);
            }
            var session = root["session"];
            if (session == null || session.Type != JTokenType.String || ((string)session).Length == 0 || ((string)session).Length > 64)
            {
                return "session is not 1 to 64 characters of text";
            }
            if (!TryWhole(root["sequence"], out var sequence) || sequence < 1)
            {
                return "sequence is not a whole number from 1 up";
            }
            if (!TryTime(root["time_unix_s"], out var time))
            {
                return "time_unix_s is not a time";
            }
            var source = root["source"];
            if (source == null || source.Type != JTokenType.String || ((string)source).Length == 0)
            {
                return "source is not a name";
            }
            if (!TryWhole(root["width"], out var width) || width < 1 || width > 65535)
            {
                return "width is not a number of pixels";
            }
            if (!TryWhole(root["height"], out var height) || height < 1 || height > 65535)
            {
                return "height is not a number of pixels";
            }
            if (!TryNumber(root["fov_h_rad"], out var fov) || !(fov > 0) || !(fov < Math.PI))
            {
                return "fov_h_rad is not an angle between 0 and pi";
            }

            var rawCamera = root["camera"];
            if (rawCamera == null)
            {
                return "camera is missing";
            }
            CameraAim? camera = null;
            if (!IsNull(rawCamera))
            {
                if (!(rawCamera is JObject c)
                    || !TryNumber(c["yaw_rad"], out var yaw)
                    || !TryNumber(c["pitch_rad"], out var pitch)
                    || !TryNumber(c["roll_rad"], out var roll))
                {
                    return "camera is not null or an object with yaw_rad, pitch_rad and roll_rad";
                }
                camera = new CameraAim(Angles.WrapTwoPi(yaw), pitch, roll);
            }

            var rawTelemetryTime = root["telemetry_time_unix_s"];
            if (rawTelemetryTime == null)
            {
                return "telemetry_time_unix_s is missing";
            }
            double? telemetryTime = null;
            if (!IsNull(rawTelemetryTime))
            {
                if (!TryTime(rawTelemetryTime, out var seconds))
                {
                    return "telemetry_time_unix_s is not a time or null";
                }
                telemetryTime = seconds;
            }

            header = new VideoFrameHeader
            {
                Session = (string)session,
                Sequence = sequence,
                TimeUnixS = time,
                Source = (string)source,
                Width = (int)width,
                Height = (int)height,
                FovHRad = fov,
                Camera = camera,
                TelemetryTimeUnixS = telemetryTime,
            };
            return null;
        }

        private static bool IsNull(JToken token)
        {
            return token != null && token.Type == JTokenType.Null;
        }

        private static bool IsText(JToken token, string text)
        {
            return token != null && token.Type == JTokenType.String && (string)token == text;
        }

        private static bool TryNumber(JToken token, out double value)
        {
            value = 0;
            if (token == null || (token.Type != JTokenType.Integer && token.Type != JTokenType.Float))
            {
                return false;
            }
            try
            {
                value = (double)token;
            }
            catch (OverflowException)
            {
                return false;
            }
            return !double.IsNaN(value) && !double.IsInfinity(value);
        }

        /// <summary>A whole number that fits in a long. Like JSON Schema, 960.0 counts as one.</summary>
        private static bool TryWhole(JToken token, out long value)
        {
            value = 0;
            if (token != null && token.Type == JTokenType.Integer)
            {
                try
                {
                    value = (long)token;
                    return true;
                }
                catch (OverflowException)
                {
                    return false; // larger than a long holds
                }
            }
            // 2^63 is the first number past a long; doubles up to there are exact longs.
            if (!TryNumber(token, out var number) || number != Math.Floor(number) || Math.Abs(number) >= 9.2233720368547758E18)
            {
                return false;
            }
            value = (long)number;
            return true;
        }

        private static bool TryTime(JToken token, out double seconds)
        {
            return TryNumber(token, out seconds) && seconds >= 0;
        }

        private static string Describe(JToken token)
        {
            return token == null ? "missing" : token.ToString(Formatting.None);
        }
    }
}
