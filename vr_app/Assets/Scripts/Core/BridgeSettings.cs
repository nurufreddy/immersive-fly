// Where the bridge is. The headset is a separate device on the Wi-Fi, so it needs the
// ground PC's address. The app reads it from settings.json in its files folder, for example:
//
//   { "bridge_host": "192.168.1.189" }
//
// telemetry_port (default 8765), head_port (default 8767) and video_port (default 8768, for
// fly-video's camera pictures, which run on the same ground PC) are optional. Without the
// file the app uses 127.0.0.1, which is the ground PC itself: right for the Unity editor and
// the Meta XR Simulator, which run there. vr_app/README.md shows how to put the file on the
// headset.

using System;
using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace ImmersiveFly.Vr.Core
{
    public sealed class BridgeSettings
    {
        public const string FileName = "settings.json";
        public const string DefaultHost = "127.0.0.1";
        public const int DefaultTelemetryPort = 8765;
        public const int DefaultHeadPort = 8767;
        public const int DefaultVideoPort = 8768;

        // A host name or an IPv4 address: letters, digits and hyphens, in parts split by dots.
        private static readonly Regex HostPattern = new Regex(
            "^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$",
            RegexOptions.CultureInvariant);

        private static readonly string[] Names = { "bridge_host", "telemetry_port", "head_port", "video_port" };

        public static readonly BridgeSettings Default =
            new BridgeSettings(DefaultHost, DefaultTelemetryPort, DefaultHeadPort, DefaultVideoPort);

        public BridgeSettings(string host, int telemetryPort, int headPort, int videoPort)
        {
            var problem = CheckHost(host)
                ?? CheckPort(telemetryPort, "telemetry_port")
                ?? CheckPort(headPort, "head_port")
                ?? CheckPort(videoPort, "video_port");
            if (problem != null)
            {
                throw new ArgumentException(problem);
            }
            Host = host;
            TelemetryPort = telemetryPort;
            HeadPort = headPort;
            VideoPort = videoPort;
        }

        public string Host { get; }
        public int TelemetryPort { get; }
        public int HeadPort { get; }

        /// <summary>fly-video's port on the ground PC.</summary>
        public int VideoPort { get; }

        /// <summary>The telemetry WebSocket, for example ws://192.168.1.189:8765.</summary>
        public string TelemetryUrl => "ws://" + Host + ":" + TelemetryPort.ToString(CultureInfo.InvariantCulture);

        public Uri TelemetryUri => new Uri(TelemetryUrl);

        /// <summary>fly-video, for example http://192.168.1.189:8768.</summary>
        public string VideoUrl => "http://" + Host + ":" + VideoPort.ToString(CultureInfo.InvariantCulture);

        /// <summary>Read settings.json.</summary>
        /// <returns>false with a reason in `error` when the file is not usable. The app then
        /// says so on the HUD and uses the defaults.</returns>
        public static bool TryParse(string json, out BridgeSettings settings, out string error)
        {
            settings = null;
            JToken data;
            try
            {
                using (var reader = new JsonTextReader(new StringReader(json ?? string.Empty)))
                {
                    reader.DateParseHandling = DateParseHandling.None;
                    data = JToken.ReadFrom(reader);
                }
            }
            catch (JsonException)
            {
                error = "it is not JSON";
                return false;
            }
            if (!(data is JObject root))
            {
                error = "it is not a JSON object";
                return false;
            }
            foreach (var property in root.Properties())
            {
                if (Array.IndexOf(Names, property.Name) < 0)
                {
                    error = "\"" + property.Name + "\" is not a setting (the settings are bridge_host, telemetry_port, head_port and video_port)";
                    return false;
                }
            }
            var hostToken = root["bridge_host"];
            if (hostToken == null || hostToken.Type != JTokenType.String)
            {
                error = "bridge_host is missing, for example \"bridge_host\": \"192.168.1.189\"";
                return false;
            }
            var host = ((string)hostToken).Trim();
            error = CheckHost(host);
            if (error != null)
            {
                return false;
            }
            if (!TryPort(root["telemetry_port"], DefaultTelemetryPort, "telemetry_port", out var telemetryPort, out error)
                || !TryPort(root["head_port"], DefaultHeadPort, "head_port", out var headPort, out error)
                || !TryPort(root["video_port"], DefaultVideoPort, "video_port", out var videoPort, out error))
            {
                return false;
            }
            settings = new BridgeSettings(host, telemetryPort, headPort, videoPort);
            return true;
        }

        private static bool TryPort(JToken token, int fallback, string name, out int port, out string error)
        {
            port = fallback;
            error = null;
            if (token == null)
            {
                return true;
            }
            if (token.Type != JTokenType.Integer)
            {
                error = name + " must be a whole number";
                return false;
            }
            long value;
            try
            {
                value = (long)token;
            }
            catch (OverflowException)
            {
                value = -1; // larger than any number a long holds: out of range all the same
            }
            error = value < 1 || value > 65535 ? CheckPort(-1, name) : null;
            if (error != null)
            {
                return false;
            }
            port = (int)value;
            return true;
        }

        private static string CheckHost(string host)
        {
            if (string.IsNullOrEmpty(host) || host.Length > 253 || !HostPattern.IsMatch(host) || !IsIPv4IfNumeric(host))
            {
                return "bridge_host must be the ground PC's address, such as 192.168.1.189, without ws:// or a port";
            }
            return null;
        }

        /// <summary>Only digits and dots must be four numbers from 0 to 255, like 192.168.1.189.</summary>
        private static bool IsIPv4IfNumeric(string host)
        {
            foreach (var c in host)
            {
                if (c != '.' && (c < '0' || c > '9'))
                {
                    return true; // a name, not a numeric address
                }
            }
            var parts = host.Split('.');
            if (parts.Length != 4)
            {
                return false;
            }
            foreach (var part in parts)
            {
                if (part.Length == 0 || part.Length > 3 || int.Parse(part, CultureInfo.InvariantCulture) > 255)
                {
                    return false;
                }
            }
            return true;
        }

        private static string CheckPort(int port, string name)
        {
            return port < 1 || port > 65535 ? name + " must be from 1 to 65535" : null;
        }
    }
}
