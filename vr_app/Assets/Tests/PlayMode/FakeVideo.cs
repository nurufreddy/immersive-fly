// A stand-in for fly-video in the PlayMode tests: an HTTP server on this computer that
// answers GET /frame.jpg the way fly-video does (ground/video/src/fly_video/server.py). Each
// answer is a JPEG with its header in X-Fly-Frame (interfaces/video.schema.json), about 30
// per second, or 204 No Content with X-Fly-Session after the wait when it has no pictures.
// The test sets where the camera points, and the server records what the app asked for.

using System;
using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace ImmersiveFly.Vr.PlayModeTests
{
    internal sealed class FakeVideo : IDisposable
    {
        /// <summary>fly-video makes a picture every 33 ms; the fake answers after as long.</summary>
        private const int PictureEveryMs = 33;

        private readonly object _gate = new object();
        private readonly TcpListener _listener;
        private readonly byte[] _jpeg;
        private readonly int _width;
        private readonly int _height;
        private string _session = "fakevideo0001";
        private long _sequence;
        private string _source = "sim";
        private double? _yawRad;
        private double _pitchRad;
        private double _fovRad = 1.11701;
        private bool _noPictures;
        private long _served;
        private volatile bool _stopped;

        /// <param name="jpeg">The picture to send, width by height pixels.</param>
        public FakeVideo(byte[] jpeg, int width, int height)
        {
            _jpeg = jpeg;
            _width = width;
            _height = height;
            _listener = new TcpListener(IPAddress.Loopback, 0);
            _listener.Start();
            Port = ((IPEndPoint)_listener.LocalEndpoint).Port;
            Task.Run(Accept);
        }

        public int Port { get; }

        /// <summary>What the app asked for, in order: the path and query of each request.</summary>
        public readonly ConcurrentQueue<string> Requests = new ConcurrentQueue<string>();

        /// <summary>Pictures sent so far.</summary>
        public long Served => Interlocked.Read(ref _served);

        /// <summary>Where the camera points in the next pictures: yaw clockwise from north, or
        /// null for no direction (like the test pattern).</summary>
        public void Camera(double? yawDeg, double pitchDeg = 0, string source = "sim")
        {
            lock (_gate)
            {
                _yawRad = yawDeg == null ? (double?)null : PlayHelpers.Rad(yawDeg.Value);
                _pitchRad = PlayHelpers.Rad(pitchDeg);
                _source = source;
            }
        }

        public void FieldOfView(double degrees)
        {
            lock (_gate)
            {
                _fovRad = PlayHelpers.Rad(degrees);
            }
        }

        /// <summary>true: answer 204 after the wait, like fly-video when no picture comes.</summary>
        public void NoPictures(bool none)
        {
            lock (_gate)
            {
                _noPictures = none;
            }
        }

        /// <summary>Like fly-video starting again: a new session, numbered from 1.</summary>
        public void Restart(string session)
        {
            lock (_gate)
            {
                _session = session;
                _sequence = 0;
                _noPictures = false;
            }
        }

        public void Dispose()
        {
            _stopped = true;
            _listener.Stop();
        }

        private void Accept()
        {
            while (!_stopped)
            {
                TcpClient client;
                try
                {
                    client = _listener.AcceptTcpClient();
                }
                catch (Exception e) when (e is SocketException || e is ObjectDisposedException || e is InvalidOperationException)
                {
                    return; // the test ended
                }
                Task.Run(() => Answer(client));
            }
        }

        private void Answer(TcpClient client)
        {
            try
            {
                using (client)
                {
                    var stream = client.GetStream();
                    stream.ReadTimeout = 5000;
                    var target = ReadTarget(stream);
                    if (target == null)
                    {
                        return;
                    }
                    Requests.Enqueue(target);
                    bool none;
                    string session;
                    lock (_gate)
                    {
                        none = _noPictures;
                        session = _session;
                    }
                    if (!target.StartsWith("/frame.jpg", StringComparison.Ordinal))
                    {
                        Write(stream, "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n", null);
                        return;
                    }
                    if (none)
                    {
                        Thread.Sleep((int)(WaitS(target) * 1000));
                        Write(stream, "HTTP/1.1 204 No Content\r\nCache-Control: no-store\r\nX-Fly-Session: " + session + "\r\nConnection: close\r\n\r\n", null);
                        return;
                    }
                    Thread.Sleep(PictureEveryMs);
                    if (_stopped)
                    {
                        return;
                    }
                    var header = NextHeader();
                    Write(
                        stream,
                        "HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\nContent-Length: " + _jpeg.Length
                        + "\r\nCache-Control: no-store\r\nX-Fly-Frame: " + header + "\r\nConnection: close\r\n\r\n",
                        _jpeg);
                    Interlocked.Increment(ref _served);
                }
            }
            catch (Exception e) when (e is IOException || e is SocketException || e is ObjectDisposedException)
            {
                // The app gave up on this request (it stopped, or the test ended).
            }
        }

        private string NextHeader()
        {
            lock (_gate)
            {
                _sequence += 1;
                var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0;
                var header = new JObject
                {
                    ["type"] = "video_frame",
                    ["version"] = 1,
                    ["session"] = _session,
                    ["sequence"] = _sequence,
                    ["time_unix_s"] = now,
                    ["source"] = _source,
                    ["width"] = _width,
                    ["height"] = _height,
                    ["fov_h_rad"] = _fovRad,
                    ["camera"] = _yawRad == null
                        ? (JToken)JValue.CreateNull()
                        : new JObject { ["yaw_rad"] = _yawRad.Value, ["pitch_rad"] = _pitchRad, ["roll_rad"] = 0.0 },
                    ["telemetry_time_unix_s"] = _yawRad == null ? (JToken)JValue.CreateNull() : now - 0.05,
                };
                return header.ToString(Formatting.None);
            }
        }

        /// <summary>The wait the app asked for (wait=2), as fly-video reads it.</summary>
        private static double WaitS(string target)
        {
            var at = target.IndexOf("wait=", StringComparison.Ordinal);
            if (at < 0)
            {
                return 2;
            }
            var end = target.IndexOf('&', at);
            var text = end < 0 ? target.Substring(at + 5) : target.Substring(at + 5, end - at - 5);
            return double.TryParse(text, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var s)
                ? Math.Max(0, Math.Min(10, s))
                : 2;
        }

        /// <summary>The request line's target ("/frame.jpg?wait=2"), after reading the whole
        /// request head. null when the client left first.</summary>
        private static string ReadTarget(NetworkStream stream)
        {
            var head = new StringBuilder();
            var one = new byte[1];
            while (!head.ToString().EndsWith("\r\n\r\n", StringComparison.Ordinal))
            {
                if (stream.Read(one, 0, 1) != 1 || head.Length > 16 * 1024)
                {
                    return null;
                }
                head.Append((char)one[0]);
            }
            var parts = head.ToString().Split(new[] { "\r\n" }, StringSplitOptions.None)[0].Split(' ');
            return parts.Length >= 2 ? parts[1] : null;
        }

        private static void Write(NetworkStream stream, string head, byte[] body)
        {
            var bytes = Encoding.ASCII.GetBytes(head);
            stream.Write(bytes, 0, bytes.Length);
            if (body != null)
            {
                stream.Write(body, 0, body.Length);
            }
            stream.Flush();
        }
    }
}
