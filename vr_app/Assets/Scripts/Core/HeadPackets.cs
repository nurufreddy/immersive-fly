// Head packets for the bridge (interfaces/head.schema.json), the same packets fly-look
// sends (ground/controls). The VR app sends one 50 times per second over UDP; the bridge
// points the camera gimbal there, in SITL only. Head angles never control flight.

using System;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using Newtonsoft.Json;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>Writes the head packets of one run of the app (one session).</summary>
    public sealed class HeadPacketWriter
    {
        public const int PacketVersion = 1;
        public const double YawLimit = 3.1416; // radians, a little above pi, like the schema
        public const double PitchLimit = 1.5708; // radians, a little above pi / 2
        public const int MaxDetail = 200;

        /// <summary>A random ID for this run. A new run starts a new session.</summary>
        public string Session { get; }

        /// <summary>The number the next packet gets. Counts up from 0.</summary>
        public long Sequence { get; private set; }

        public HeadPacketWriter(string session = null)
        {
            Session = string.IsNullOrEmpty(session) ? NewSession() : session;
            if (Session.Length > 64)
            {
                throw new ArgumentException("A session is at most 64 characters.", nameof(session));
            }
        }

        /// <summary>Where the pilot looks now.</summary>
        public string Active(HeadAngles angles)
        {
            Check(angles.YawRad, YawLimit, "yaw");
            Check(angles.PitchRad, PitchLimit, "pitch");
            return Write("active", angles.YawRad, angles.PitchRad, null);
        }

        /// <summary>The headset lost the head, for example it was taken off: the bridge
        /// centers the camera.</summary>
        public string Lost(string detail)
        {
            return Write("lost", null, null, detail);
        }

        /// <summary>The app is closing: the bridge centers the camera.</summary>
        public string Stopped(string detail)
        {
            return Write("stopped", null, null, detail);
        }

        private string Write(string state, double? yaw, double? pitch, string detail)
        {
            if (detail != null && detail.Length > MaxDetail)
            {
                detail = detail.Substring(0, MaxDetail);
            }
            using (var text = new StringWriter(CultureInfo.InvariantCulture))
            using (var json = new JsonTextWriter(text))
            {
                json.WriteStartObject();
                json.WritePropertyName("type");
                json.WriteValue("head");
                json.WritePropertyName("version");
                json.WriteValue(PacketVersion);
                json.WritePropertyName("session");
                json.WriteValue(Session);
                json.WritePropertyName("sequence");
                json.WriteValue(Sequence);
                json.WritePropertyName("state");
                json.WriteValue(state);
                json.WritePropertyName("yaw_rad");
                json.WriteValue(yaw);
                json.WritePropertyName("pitch_rad");
                json.WriteValue(pitch);
                json.WritePropertyName("detail");
                json.WriteValue(detail);
                json.WriteEndObject();
                json.Flush();
                Sequence += 1;
                return text.ToString();
            }
        }

        private static void Check(double angle, double limit, string name)
        {
            if (double.IsNaN(angle) || angle < -limit || angle > limit)
            {
                throw new ArgumentOutOfRangeException(
                    name,
                    angle,
                    FormattableString.Invariant($"The {name} must be from {-limit} to {limit} radians."));
            }
        }

        private static string NewSession()
        {
            var bytes = new byte[8];
            using (var random = RandomNumberGenerator.Create())
            {
                random.GetBytes(bytes);
            }
            return BitConverter.ToString(bytes).Replace("-", string.Empty).ToLowerInvariant();
        }
    }
}
