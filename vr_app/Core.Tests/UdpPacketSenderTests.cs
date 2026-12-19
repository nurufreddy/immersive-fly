// Head packets leave over UDP, checked with a listener on this computer.

using System;
using System.Net;
using System.Net.Sockets;
using System.Text;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class UdpPacketSenderTests
    {
        [Test]
        public void SendsEachPacketToTheBridgesPort()
        {
            using (var bridge = new UdpClient(new IPEndPoint(IPAddress.Loopback, 0)))
            {
                bridge.Client.ReceiveTimeout = 5000;
                var port = ((IPEndPoint)bridge.Client.LocalEndPoint).Port;
                using (var sender = new UdpPacketSender("127.0.0.1", port))
                {
                    var packet = new HeadPacketWriter("s").Active(new HeadAngles(0.5, -0.25));
                    Assert.That(sender.Send(packet), Is.True);
                    Assert.That(sender.Send("second"), Is.True);
                    var from = new IPEndPoint(IPAddress.Any, 0);
                    Assert.That(Encoding.UTF8.GetString(bridge.Receive(ref from)), Is.EqualTo(packet));
                    Assert.That(Encoding.UTF8.GetString(bridge.Receive(ref from)), Is.EqualTo("second"));
                    Assert.That(sender.Sent, Is.EqualTo(2));
                    Assert.That(sender.LastError, Is.Null);
                    Assert.That(sender.Target.Port, Is.EqualTo(port));
                }
            }
        }

        [Test]
        public void SendingNeedsNoBridgeToListen()
        {
            // UDP has no connection: with nothing on the port the packet is simply lost.
            using (var sender = new UdpPacketSender("127.0.0.1", TestWebSocketServer.FreePort()))
            {
                Assert.That(sender.Send("into the void"), Is.True);
            }
        }

        [Test]
        public void AClosedSenderSaysSoInsteadOfThrowing()
        {
            var sender = new UdpPacketSender("127.0.0.1", 8767);
            sender.Dispose();
            Assert.That(sender.Send("late"), Is.False);
            Assert.That(sender.LastError, Is.EqualTo("The sender is closed."));
        }

        [TestCase(0)]
        [TestCase(65536)]
        public void RefusesAPortOutOfRange(int port)
        {
            Assert.Throws<ArgumentOutOfRangeException>(() => new UdpPacketSender("127.0.0.1", port));
        }
    }
}
