// A small WebSocket server for the tests: just enough of the WebSocket protocol (RFC 6455)
// to accept a connection and send frames, so TelemetryClient is tested over real sockets.
// It can also misbehave on purpose: never answer, go quiet, or drop the connection.

using System;
using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace ImmersiveFly.Vr.Core.Tests
{
    internal sealed class TestWebSocketServer : IDisposable
    {
        private readonly TcpListener _listener;
        private readonly BlockingCollection<Connection> _accepted = new BlockingCollection<Connection>();
        private readonly ConcurrentBag<Connection> _all = new ConcurrentBag<Connection>();
        private int _connections;

        /// <param name="answer">false: accept the TCP connection but never answer the
        /// WebSocket handshake, like a machine that is not the bridge.</param>
        public TestWebSocketServer(bool answer = true)
        {
            _listener = new TcpListener(IPAddress.Loopback, 0);
            _listener.Start();
            Port = ((IPEndPoint)_listener.LocalEndpoint).Port;
            Task.Run(() => AcceptAsync(answer));
        }

        public int Port { get; }

        public Uri Uri => new Uri("ws://127.0.0.1:" + Port);

        /// <summary>Connections accepted so far.</summary>
        public int Connections => Volatile.Read(ref _connections);

        /// <summary>Wait for the next client.</summary>
        public Connection Next(double timeoutS = 5)
        {
            if (!_accepted.TryTake(out var connection, TimeSpan.FromSeconds(timeoutS)))
            {
                throw new TimeoutException("No client connected within " + timeoutS + " s.");
            }
            return connection;
        }

        /// <summary>A port on this computer where nothing listens.</summary>
        public static int FreePort()
        {
            var listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            var port = ((IPEndPoint)listener.LocalEndpoint).Port;
            listener.Stop();
            return port;
        }

        public void Dispose()
        {
            _listener.Stop();
            foreach (var connection in _all)
            {
                connection.Dispose();
            }
        }

        private async Task AcceptAsync(bool answer)
        {
            while (true)
            {
                TcpClient client;
                try
                {
                    client = await _listener.AcceptTcpClientAsync().ConfigureAwait(false);
                }
                catch (Exception error) when (error is SocketException || error is ObjectDisposedException || error is InvalidOperationException)
                {
                    return; // stopped
                }
                var connection = new Connection(client);
                _all.Add(connection);
                if (answer)
                {
                    try
                    {
                        connection.Handshake();
                    }
                    catch (Exception error) when (error is IOException || error is SocketException || error is ObjectDisposedException)
                    {
                        connection.Dispose();
                        continue;
                    }
                }
                Interlocked.Increment(ref _connections);
                _accepted.Add(connection);
            }
        }

        internal sealed class Connection : IDisposable
        {
            private const string Magic = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";

            private readonly TcpClient _client;
            private readonly NetworkStream _stream;

            public Connection(TcpClient client)
            {
                _client = client;
                _stream = client.GetStream();
            }

            /// <summary>Read the client's upgrade request and accept it.</summary>
            public void Handshake()
            {
                _stream.ReadTimeout = 5000;
                var request = new StringBuilder();
                var one = new byte[1];
                while (!request.ToString().EndsWith("\r\n\r\n", StringComparison.Ordinal))
                {
                    if (_stream.Read(one, 0, 1) != 1 || request.Length > 8192)
                    {
                        throw new IOException("The client did not send a whole request.");
                    }
                    request.Append((char)one[0]);
                }
                string key = null;
                foreach (var line in request.ToString().Split("\r\n"))
                {
                    if (line.StartsWith("Sec-WebSocket-Key:", StringComparison.OrdinalIgnoreCase))
                    {
                        key = line.Substring("Sec-WebSocket-Key:".Length).Trim();
                    }
                }
                if (key == null)
                {
                    throw new IOException("Not a WebSocket request.");
                }
                var accept = Convert.ToBase64String(SHA1.HashData(Encoding.ASCII.GetBytes(key + Magic)));
                var response = "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                    + "Sec-WebSocket-Accept: " + accept + "\r\n\r\n";
                var bytes = Encoding.ASCII.GetBytes(response);
                _stream.Write(bytes, 0, bytes.Length);
            }

            public void SendText(string text)
            {
                Send(0x1, Encoding.UTF8.GetBytes(text), true);
            }

            public void SendBinary(byte[] data)
            {
                Send(0x2, data, true);
            }

            /// <summary>One text message in several WebSocket frames.</summary>
            public void SendInPieces(string text, int pieces)
            {
                var bytes = Encoding.UTF8.GetBytes(text);
                var size = (bytes.Length + pieces - 1) / pieces;
                for (var i = 0; i < pieces; i++)
                {
                    var start = i * size;
                    var count = Math.Max(0, Math.Min(size, bytes.Length - start));
                    var piece = new byte[count];
                    Array.Copy(bytes, start, piece, 0, count);
                    Send(i == 0 ? 0x1 : 0x0, piece, i == pieces - 1);
                }
            }

            /// <summary>Close politely: a close frame (1000, normal).</summary>
            public void SendClose()
            {
                Send(0x8, new byte[] { 0x03, 0xE8 }, true);
            }

            /// <summary>Drop the connection without a word, like a crash or lost Wi-Fi.</summary>
            public void Drop()
            {
                _client.Client.LingerState = new LingerOption(true, 0);
                _client.Close();
            }

            /// <summary>Wait until the client ends the connection: it closes its side or
            /// answers with a close frame.</summary>
            public bool WaitForClientClose(double timeoutS = 5)
            {
                _stream.ReadTimeout = (int)(timeoutS * 1000);
                var buffer = new byte[256];
                try
                {
                    while (true)
                    {
                        var read = _stream.Read(buffer, 0, buffer.Length);
                        if (read == 0 || (buffer[0] & 0x0F) == 0x8)
                        {
                            return true;
                        }
                    }
                }
                catch (IOException error) when (error.InnerException is SocketException socket
                    && socket.SocketErrorCode != SocketError.TimedOut && socket.SocketErrorCode != SocketError.WouldBlock)
                {
                    return true; // reset by the client
                }
                catch (IOException)
                {
                    return false; // timed out
                }
                catch (ObjectDisposedException)
                {
                    return true;
                }
            }

            public void Dispose()
            {
                _client.Dispose();
            }

            private void Send(int opcode, byte[] payload, bool final)
            {
                var length = payload.Length;
                byte[] header;
                var first = (byte)((final ? 0x80 : 0x00) | opcode);
                if (length < 126)
                {
                    header = new[] { first, (byte)length };
                }
                else if (length <= 0xFFFF)
                {
                    header = new[] { first, (byte)126, (byte)(length >> 8), (byte)length };
                }
                else
                {
                    header = new byte[10];
                    header[0] = first;
                    header[1] = 127;
                    for (var i = 0; i < 8; i++)
                    {
                        header[9 - i] = (byte)((long)length >> (8 * i));
                    }
                }
                _stream.Write(header, 0, header.Length);
                _stream.Write(payload, 0, payload.Length);
                _stream.Flush();
            }
        }
    }
}
