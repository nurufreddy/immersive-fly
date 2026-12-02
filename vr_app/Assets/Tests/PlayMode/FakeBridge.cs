// A stand-in for the bridge in the PlayMode tests: a WebSocket server that sends telemetry
// frames (just enough of RFC 6455 for one client), and a UDP port that collects the app's
// head packets.

using System;
using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace ImmersiveFly.Vr.PlayModeTests
{
    internal sealed class FakeBridge : IDisposable
    {
        private const string Magic = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";

        private readonly TcpListener _listener;
        private readonly UdpClient _head;
        private volatile NetworkStream _stream;
        private TcpClient _client;

        public FakeBridge()
        {
            _listener = new TcpListener(IPAddress.Loopback, 0);
            _listener.Start();
            TelemetryPort = ((IPEndPoint)_listener.LocalEndpoint).Port;
            _head = new UdpClient(new IPEndPoint(IPAddress.Loopback, 0));
            HeadPort = ((IPEndPoint)_head.Client.LocalEndPoint).Port;
            Task.Run(Accept);
            Task.Run(CollectHeadPackets);
        }

        public int TelemetryPort { get; }
        public int HeadPort { get; }

        /// <summary>The app connected to the telemetry WebSocket.</summary>
        public bool Connected => _stream != null;

        public readonly ConcurrentQueue<JObject> HeadPackets = new ConcurrentQueue<JObject>();

        public void Send(JObject frame)
        {
            var payload = Encoding.UTF8.GetBytes(frame.ToString(Formatting.None));
            var stream = _stream;
            byte[] header = payload.Length < 126
                ? new[] { (byte)0x81, (byte)payload.Length }
                : new[] { (byte)0x81, (byte)126, (byte)(payload.Length >> 8), (byte)payload.Length };
            stream.Write(header, 0, header.Length);
            stream.Write(payload, 0, payload.Length);
            stream.Flush();
        }

        public void Dispose()
        {
            _listener.Stop();
            _head.Dispose();
            _client?.Dispose();
        }

        private void Accept()
        {
            try
            {
                var client = _listener.AcceptTcpClient();
                var stream = client.GetStream();
                var request = new StringBuilder();
                var one = new byte[1];
                while (!request.ToString().EndsWith("\r\n\r\n", StringComparison.Ordinal))
                {
                    if (stream.Read(one, 0, 1) != 1)
                    {
                        return;
                    }
                    request.Append((char)one[0]);
                }
                string key = null;
                foreach (var line in request.ToString().Split(new[] { "\r\n" }, StringSplitOptions.None))
                {
                    if (line.StartsWith("Sec-WebSocket-Key:", StringComparison.OrdinalIgnoreCase))
                    {
                        key = line.Substring("Sec-WebSocket-Key:".Length).Trim();
                    }
                }
                string accept;
                using (var sha1 = SHA1.Create())
                {
                    accept = Convert.ToBase64String(sha1.ComputeHash(Encoding.ASCII.GetBytes(key + Magic)));
                }
                var response = Encoding.ASCII.GetBytes(
                    "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: "
                    + accept + "\r\n\r\n");
                stream.Write(response, 0, response.Length);
                _client = client;
                _stream = stream;
            }
            catch (Exception e) when (e is SocketException || e is IOException || e is ObjectDisposedException || e is InvalidOperationException)
            {
                // The test ended first.
            }
        }

        private void CollectHeadPackets()
        {
            while (true)
            {
                try
                {
                    var from = new IPEndPoint(IPAddress.Any, 0);
                    var data = _head.Receive(ref from);
                    HeadPackets.Enqueue(JObject.Parse(Encoding.UTF8.GetString(data)));
                }
                catch (Exception e) when (e is SocketException || e is ObjectDisposedException)
                {
                    return;
                }
            }
        }
    }
}
