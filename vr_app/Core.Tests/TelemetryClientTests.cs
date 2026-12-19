// The telemetry connection over real sockets: frames arrive whole and in order, and every
// way a connection can end leads to a new one, the same as the cockpit display.
// Short delays keep the tests fast; the app uses 1 s and 3 s.

using System;
using System.Linq;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class TelemetryClientTests
    {
        private const double Reconnect = 0.05;
        private const double Dead = 0.6;

        private static TelemetryClient Client(Uri uri, double deadAfterS = Dead)
        {
            return new TelemetryClient(uri, Reconnect, deadAfterS);
        }

        [Test]
        public void HandsOverFramesWholeAndInOrder()
        {
            using (var server = new TestWebSocketServer())
            using (var client = Client(server.Uri, deadAfterS: 5))
            {
                var got = new Received();
                client.Start();
                var bridge = server.Next();
                var big = new string('x', 100 * 1024); // larger than the client's 16 KB buffer
                bridge.SendText("one");
                bridge.SendText(big);
                bridge.SendInPieces("three in pieces", 3);
                Check.Eventually(() => { got.Poll(client); return got.Messages.Count == 3; }, "three messages");
                Assert.That(got.Messages, Is.EqualTo(new[] { "one", big, "three in pieces" }));
                Assert.That(got.All.Take(2), Is.EqualTo(new object[] { SocketStatus.Connecting, SocketStatus.Open }));
            }
        }

        [Test]
        public void IgnoresBinaryMessagesLikeTheDisplay()
        {
            using (var server = new TestWebSocketServer())
            using (var client = Client(server.Uri, deadAfterS: 5))
            {
                var got = new Received();
                client.Start();
                var bridge = server.Next();
                bridge.SendBinary(new byte[] { 1, 2, 3 });
                bridge.SendText("text");
                Check.Eventually(() => { got.Poll(client); return got.Messages.Count == 1; }, "one message");
                Assert.That(got.Messages.Single(), Is.EqualTo("text"));
            }
        }

        [Test]
        public void ConnectsAgainWhenTheBridgeClosesTheConnection()
        {
            using (var server = new TestWebSocketServer())
            using (var client = Client(server.Uri, deadAfterS: 5))
            {
                var got = new Received();
                client.Start();
                server.Next().SendClose();
                var second = server.Next();
                second.SendText("after");
                Check.Eventually(() => { got.Poll(client); return got.Messages.Contains("after"); }, "a frame on the new connection");
                Assert.That(got.Count(SocketStatus.Closed), Is.GreaterThanOrEqualTo(1));
                Assert.That(got.Count(SocketStatus.Open), Is.EqualTo(2));
                Assert.That(client.LastError, Is.EqualTo("The bridge closed the connection."));
            }
        }

        [Test]
        public void ConnectsAgainWhenTheConnectionDrops()
        {
            using (var server = new TestWebSocketServer())
            using (var client = Client(server.Uri, deadAfterS: 5))
            {
                var got = new Received();
                client.Start();
                server.Next().Drop();
                server.Next().SendText("back");
                Check.Eventually(() => { got.Poll(client); return got.Messages.Contains("back"); }, "a frame after the drop");
                Assert.That(got.Count(SocketStatus.Closed), Is.GreaterThanOrEqualTo(1));
            }
        }

        [Test]
        public void ClosesAQuietConnectionAndOpensANewOne()
        {
            using (var server = new TestWebSocketServer())
            using (var client = Client(server.Uri))
            {
                var got = new Received();
                client.Start();
                var quiet = server.Next();
                quiet.SendText("then nothing");
                Assert.That(quiet.WaitForClientClose(), Is.True, "the client should close a quiet connection");
                server.Next().SendText("fresh");
                Check.Eventually(() => { got.Poll(client); return got.Messages.Contains("fresh"); }, "a frame on the fresh connection");
                Assert.That(got.Messages.First(), Is.EqualTo("then nothing"));
            }
        }

        [Test]
        public void KeepsTryingWhileNoBridgeRuns()
        {
            using (var client = Client(new Uri("ws://127.0.0.1:" + TestWebSocketServer.FreePort())))
            {
                var got = new Received();
                client.Start();
                Check.Eventually(() => { got.Poll(client); return got.Count(SocketStatus.Connecting) >= 3; }, "three tries");
                Assert.That(got.Count(SocketStatus.Open), Is.EqualTo(0));
                Assert.That(got.Count(SocketStatus.Closed), Is.GreaterThanOrEqualTo(2));
                Assert.That(client.LastError, Is.Not.Null.And.Not.Empty);
            }
        }

        [Test]
        public void GivesUpOnAConnectionThatNeverOpens()
        {
            using (var server = new TestWebSocketServer(answer: false))
            using (var client = Client(server.Uri))
            {
                var got = new Received();
                client.Start();
                Check.Eventually(() => { got.Poll(client); return got.Count(SocketStatus.Closed) >= 1; }, "a closed status");
                Assert.That(got.Count(SocketStatus.Open), Is.EqualTo(0));
                Check.Eventually(() => server.Connections >= 2, "a second try");
                Assert.That(client.LastError, Does.StartWith("No answer from ws://127.0.0.1:"));
            }
        }

        [Test]
        public void StopEndsTheConnectionAndTheEvents()
        {
            using (var server = new TestWebSocketServer())
            using (var client = Client(server.Uri, deadAfterS: 5))
            {
                var got = new Received();
                client.Start();
                var bridge = server.Next();
                bridge.SendText("before");
                Check.Eventually(() => { got.Poll(client); return got.Messages.Count == 1; }, "the first frame");
                client.Stop();
                Assert.That(client.Running, Is.False);
                Assert.That(bridge.WaitForClientClose(), Is.True, "Stop should close the connection");
                got.Poll(client);
                Assert.That(got.Statuses.Last(), Is.EqualTo(SocketStatus.Closed));
                var after = got.All.Count;
                System.Threading.Thread.Sleep(200);
                got.Poll(client);
                Assert.That(got.All.Count, Is.EqualTo(after), "nothing more after Stop");
                Assert.That(server.Connections, Is.EqualTo(1), "no new connection after Stop");
            }
        }

        [Test]
        public void KeepsTheNewestEventsWhenNobodyCollectsThem()
        {
            using (var server = new TestWebSocketServer())
            using (var client = Client(server.Uri, deadAfterS: 5))
            {
                client.Start();
                var bridge = server.Next();
                // Like a paused app: frames keep coming but nobody polls.
                for (var i = 0; i < TelemetryClient.MaxPendingEvents + 50; i++)
                {
                    bridge.SendText(i.ToString(System.Globalization.CultureInfo.InvariantCulture));
                }
                bridge.SendText("last");
                // On this computer the frames arrive within milliseconds; a second is plenty.
                System.Threading.Thread.Sleep(1000);
                var got = new Received();
                got.Poll(client);
                // 253 events (2 statuses, 251 frames) for 200 places: the oldest went, among
                // them both statuses, and the current status comes at the end.
                Assert.That(got.Messages.Count, Is.EqualTo(TelemetryClient.MaxPendingEvents));
                Assert.That(got.Messages.Last(), Is.EqualTo("last"));
                Assert.That(got.Statuses, Is.EqualTo(new[] { SocketStatus.Open }));
                Assert.That(got.All.Last(), Is.EqualTo(SocketStatus.Open));
            }
        }

        [Test]
        public void RefusesAnAddressThatIsNotAWebSocket()
        {
            Assert.Throws<ArgumentException>(() => new TelemetryClient(new Uri("http://127.0.0.1:8765")));
        }
    }
}
