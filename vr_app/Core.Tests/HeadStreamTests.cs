// Head packets at 50 per second from frames at the headset's rates, checked against
// interfaces/head.schema.json.

using System;
using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json.Linq;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class HeadStreamTests
    {
        private static readonly HeadReading Ahead = HeadReading.Tracking(Orientation.Identity);

        /// <summary>Run frames at the given rate for some seconds; returns the packets.</summary>
        private static List<string> Run(HeadStream stream, double fps, double seconds, double startS = 0)
        {
            var packets = new List<string>();
            var frames = (int)Math.Round(fps * seconds);
            for (var i = 0; i < frames; i++)
            {
                var packet = stream.Next(startS + i / fps, Ahead);
                if (packet != null)
                {
                    packets.Add(packet);
                }
            }
            return packets;
        }

        [TestCase(72)]
        [TestCase(90)]
        [TestCase(120)]
        public void SendsFiftyPerSecondAtTheHeadsetsFrameRates(double fps)
        {
            var packets = Run(new HeadStream(), fps, 10);
            Assert.That(packets.Count, Is.InRange(499, 501));
        }

        [Test]
        public void SendsOnePerFrameWhenFramesAreSlowerThanFiftyPerSecond()
        {
            Assert.That(Run(new HeadStream(), 30, 10).Count, Is.EqualTo(300));
        }

        [Test]
        public void DoesNotSendABurstAfterASlowFrame()
        {
            var stream = new HeadStream();
            Run(stream, 72, 1);
            // Half a second without frames, then 0.1 s of frames: about 5 packets, not 30.
            var after = Run(stream, 72, 0.1, startS: 1.5);
            Assert.That(after.Count, Is.InRange(4, 6));
        }

        [Test]
        public void SaysWhereTheHeadPointsWhileTracked()
        {
            var stream = new HeadStream();
            var text = stream.Next(0, HeadReading.Tracking(UnityMath.Euler(-20, 35, 0)));
            Assert.That(Schemas.HeadAccepts(text), Is.True, text);
            var packet = JObject.Parse(text);
            Assert.That((string)packet["state"], Is.EqualTo("active"));
            Assert.That((double)packet["yaw_rad"], Is.EqualTo(UnityMath.Rad(35)).Within(1e-9));
            Assert.That((double)packet["pitch_rad"], Is.EqualTo(UnityMath.Rad(20)).Within(1e-9));
            Assert.That(stream.State, Is.EqualTo("active"));
            Assert.That(stream.Angles.YawRad, Is.EqualTo(UnityMath.Rad(35)).Within(1e-9));
        }

        [Test]
        public void SaysLostWithTheReasonWhileNotTracked()
        {
            var stream = new HeadStream();
            var text = stream.Next(0, HeadReading.NotTracked("The headset was taken off."));
            Assert.That(Schemas.HeadAccepts(text), Is.True, text);
            var packet = JObject.Parse(text);
            Assert.That((string)packet["state"], Is.EqualTo("lost"));
            Assert.That((string)packet["detail"], Is.EqualTo("The headset was taken off."));
            Assert.That(packet["yaw_rad"].Type, Is.EqualTo(JTokenType.Null));
            Assert.That(stream.State, Is.EqualTo("lost"));
            Assert.That(stream.Detail, Is.EqualTo("The headset was taken off."));
        }

        [Test]
        public void AnOrientationThatIsNotUsableCountsAsLost()
        {
            var stream = new HeadStream();
            var packet = JObject.Parse(stream.Next(0, HeadReading.Tracking(new Orientation(0, 0, 0, 0))));
            Assert.That((string)packet["state"], Is.EqualTo("lost"));
            Assert.That((string)packet["detail"], Is.EqualTo("The headset's orientation is not usable."));
        }

        [Test]
        public void RecenteringMakesTheWayThePilotFacesStraightAhead()
        {
            var stream = new HeadStream();
            Assert.That(stream.Tracker.Recenter(UnityMath.Euler(0, 90, 0)), Is.True);
            var packet = JObject.Parse(stream.Next(0, HeadReading.Tracking(UnityMath.Euler(0, 100, 0))));
            Assert.That((double)packet["yaw_rad"], Is.EqualTo(UnityMath.Rad(10)).Within(1e-9));
        }

        [Test]
        public void SaysStoppedThreeTimesOnTheWayOut()
        {
            var stream = new HeadStream();
            var first = JObject.Parse(stream.Next(0, Ahead));
            var stops = stream.Stop("The VR app closed.");
            Assert.That(stops.Length, Is.EqualTo(HeadStream.StopPackets));
            var sequences = new List<long> { (long)first["sequence"] };
            foreach (var text in stops)
            {
                Assert.That(Schemas.HeadAccepts(text), Is.True, text);
                var packet = JObject.Parse(text);
                Assert.That((string)packet["state"], Is.EqualTo("stopped"));
                Assert.That((string)packet["session"], Is.EqualTo(stream.Session));
                Assert.That((string)packet["detail"], Is.EqualTo("The VR app closed."));
                sequences.Add((long)packet["sequence"]);
            }
            Assert.That(sequences, Is.EqualTo(new long[] { 0, 1, 2, 3 }));
            Assert.That(stream.State, Is.EqualTo("stopped"));
            // Starting again (the app came back) sends at once.
            Assert.That(stream.Next(0.001, Ahead), Is.Not.Null);
        }

        [Test]
        public void SaysLostThreeTimesWhenTheAppPauses()
        {
            var stream = new HeadStream();
            stream.Next(0, Ahead);
            var packets = stream.Pause("The VR app is paused.");
            Assert.That(packets.Length, Is.EqualTo(HeadStream.StopPackets));
            foreach (var text in packets)
            {
                Assert.That(Schemas.HeadAccepts(text), Is.True, text);
                var packet = JObject.Parse(text);
                Assert.That((string)packet["state"], Is.EqualTo("lost"));
                Assert.That((string)packet["detail"], Is.EqualTo("The VR app is paused."));
            }
            Assert.That(stream.State, Is.EqualTo("lost"));
            // Back from the pause: the next packet goes at once, still counting up.
            var next = JObject.Parse(stream.Next(0.001, Ahead));
            Assert.That((string)next["state"], Is.EqualTo("active"));
            Assert.That((long)next["sequence"], Is.EqualTo(4));
        }

        [Test]
        public void EveryPacketOfARunIsValidAndCountsUp()
        {
            var stream = new HeadStream();
            var packets = new List<string>();
            var readings = new[]
            {
                HeadReading.Tracking(UnityMath.Euler(-89.9, 179.9, 30)),
                HeadReading.Tracking(UnityMath.Euler(89.9, -179.9, -30)),
                HeadReading.NotTracked(new string('x', 300)),
                HeadReading.Tracking(UnityMath.Euler(10, -45, 0)),
            };
            for (var i = 0; i < 40; i++)
            {
                // 21 ms apart, a little slower than 50 per second, so every frame sends.
                var packet = stream.Next(i * 0.021, readings[i % readings.Length]);
                Assert.That(packet, Is.Not.Null);
                packets.Add(packet);
            }
            packets.AddRange(stream.Stop("bye"));
            Assert.That(packets.All(Schemas.HeadAccepts), Is.True);
            Assert.That(packets.Select(p => (long)JObject.Parse(p)["sequence"]), Is.EqualTo(Enumerable.Range(0, packets.Count).Select(i => (long)i)));
        }
    }
}
