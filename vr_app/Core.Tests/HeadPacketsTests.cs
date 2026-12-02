// Head packets, checked against interfaces/head.schema.json.

using System;
using System.Linq;
using Newtonsoft.Json.Linq;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class HeadPacketsTests
    {
        // NUnit 4 has Assert.Throws for TestDelegate (obsolete) and for Action; C# 9 cannot
        // choose between them for a lambda, so this takes only an Action.
        private static void Throws<T>(Action code)
            where T : Exception
        {
            Assert.Throws<T>(code);
        }

        [Test]
        public void AnActivePacketSaysWhereThePilotLooks()
        {
            var writer = new HeadPacketWriter("a1b2c3d4");
            var text = writer.Active(new HeadAngles(0.61087, -0.34907));
            Assert.That(Schemas.HeadAccepts(text), Is.True, text);
            var packet = JObject.Parse(text);
            Assert.That(packet.Properties().Select(p => p.Name), Is.EqualTo(new[]
            {
                "type", "version", "session", "sequence", "state", "yaw_rad", "pitch_rad", "detail",
            }));
            Assert.That((string)packet["type"], Is.EqualTo("head"));
            Assert.That((int)packet["version"], Is.EqualTo(1));
            Assert.That((string)packet["session"], Is.EqualTo("a1b2c3d4"));
            Assert.That((string)packet["state"], Is.EqualTo("active"));
            Assert.That((double)packet["yaw_rad"], Is.EqualTo(0.61087));
            Assert.That((double)packet["pitch_rad"], Is.EqualTo(-0.34907));
            Assert.That(packet["detail"].Type, Is.EqualTo(JTokenType.Null));
        }

        [Test]
        public void LostAndStoppedPacketsHaveNoAngles()
        {
            var writer = new HeadPacketWriter();
            foreach (var text in new[] { writer.Lost("Headset taken off"), writer.Stopped("The VR app closed.") })
            {
                Assert.That(Schemas.HeadAccepts(text), Is.True, text);
                var packet = JObject.Parse(text);
                Assert.That(packet["yaw_rad"].Type, Is.EqualTo(JTokenType.Null));
                Assert.That(packet["pitch_rad"].Type, Is.EqualTo(JTokenType.Null));
            }
            Assert.That((string)JObject.Parse(writer.Lost(null))["state"], Is.EqualTo("lost"));
        }

        [Test]
        public void PacketsCountUpWithinASession()
        {
            var writer = new HeadPacketWriter();
            var sequences = Enumerable.Range(0, 3)
                .Select(_ => (long)JObject.Parse(writer.Active(new HeadAngles(0, 0)))["sequence"])
                .ToArray();
            Assert.That(sequences, Is.EqualTo(new long[] { 0, 1, 2 }));
            Assert.That((long)JObject.Parse(writer.Stopped("Bye."))["sequence"], Is.EqualTo(3));
        }

        [Test]
        public void EveryRunHasItsOwnSession()
        {
            var one = new HeadPacketWriter().Session;
            var two = new HeadPacketWriter().Session;
            Assert.That(one, Does.Match("^[0-9a-f]{16}$"));
            Assert.That(one, Is.Not.EqualTo(two));
        }

        [Test]
        public void TheLimitsAreValidAndBeyondThemIsRefused()
        {
            var writer = new HeadPacketWriter();
            Assert.That(Schemas.HeadAccepts(writer.Active(new HeadAngles(Math.PI, Math.PI / 2))), Is.True);
            Assert.That(Schemas.HeadAccepts(writer.Active(new HeadAngles(-Math.PI, -Math.PI / 2))), Is.True);
            Throws<ArgumentOutOfRangeException>(() => writer.Active(new HeadAngles(3.2, 0)));
            Throws<ArgumentOutOfRangeException>(() => writer.Active(new HeadAngles(0, -1.6)));
            Throws<ArgumentOutOfRangeException>(() => writer.Active(new HeadAngles(double.NaN, 0)));
            Throws<ArgumentOutOfRangeException>(() => writer.Active(new HeadAngles(0, double.PositiveInfinity)));
        }

        [Test]
        public void ALongReasonIsCutToFit()
        {
            var text = new HeadPacketWriter().Lost(new string('x', 300));
            Assert.That(Schemas.HeadAccepts(text), Is.True);
            Assert.That(((string)JObject.Parse(text)["detail"]).Length, Is.EqualTo(200));
        }

        [Test, SetCulture("de-DE")]
        public void NumbersUseADecimalPointOnEveryComputer()
        {
            // German writes 0,5. JSON needs 0.5 whatever the computer's language.
            var text = new HeadPacketWriter("s").Active(new HeadAngles(0.5, -0.25));
            Assert.That(text, Does.Contain("\"yaw_rad\":0.5,"));
            Assert.That(text, Does.Contain("\"pitch_rad\":-0.25,"));
            Assert.That(Schemas.HeadAccepts(text), Is.True);
        }

        [Test]
        public void ASessionLongerThanTheSchemaAllowsIsRefused()
        {
            Throws<ArgumentException>(() => new HeadPacketWriter(new string('s', 65)));
        }
    }
}
