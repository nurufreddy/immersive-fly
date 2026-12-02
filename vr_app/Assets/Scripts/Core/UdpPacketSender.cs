// Sends head packets to the bridge over UDP (ground PC, port 8767).
//
// UDP sends single packets with no connection: nothing to open, and nothing waits when the
// bridge is not running. A lost packet does not matter, because the next one follows 20 ms
// later. That suits a stream of "where the head points now".

using System;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text;

namespace ImmersiveFly.Vr.Core
{
    public sealed class UdpPacketSender : IDisposable
    {
        private readonly UdpClient _client;

        /// <summary>Sends to host:port. An IP address is used as it is. A name is looked up
        /// once, here, which can take a moment, so settings use IP addresses.</summary>
        public UdpPacketSender(string host, int port)
        {
            if (port < 1 || port > 65535)
            {
                throw new ArgumentOutOfRangeException(nameof(port), "A port is from 1 to 65535.");
            }
            if (!IPAddress.TryParse(host, out var address))
            {
                address = Dns.GetHostAddresses(host).FirstOrDefault(a => a.AddressFamily == AddressFamily.InterNetwork);
                if (address == null)
                {
                    throw new ArgumentException("No IPv4 address found for " + host + ".", nameof(host));
                }
            }
            Target = new IPEndPoint(address, port);
            _client = new UdpClient(address.AddressFamily);
        }

        public IPEndPoint Target { get; }

        /// <summary>Packets sent so far.</summary>
        public long Sent { get; private set; }

        /// <summary>Why the last send failed, or null when it worked.</summary>
        public string LastError { get; private set; }

        public bool Send(string packet)
        {
            var bytes = Encoding.UTF8.GetBytes(packet);
            try
            {
                _client.Send(bytes, bytes.Length, Target);
                Sent += 1;
                LastError = null;
                return true;
            }
            catch (SocketException error)
            {
                // For example "Network is unreachable" while the Wi-Fi is off.
                LastError = error.Message;
                return false;
            }
            catch (ObjectDisposedException)
            {
                LastError = "The sender is closed.";
                return false;
            }
        }

        public void Dispose()
        {
            _client.Dispose();
        }
    }
}
