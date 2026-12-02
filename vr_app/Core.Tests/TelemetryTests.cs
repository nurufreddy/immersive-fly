// Reading telemetry frames, checked against interfaces/telemetry.schema.json and against
// frames the bridge really sent (the cockpit display's recorded flight).

using System;
using System.IO;
using System.Linq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class TelemetryTests
    {
        private static readonly string[] Numbers =
        {
            "roll_rad", "pitch_rad", "yaw_rad", "roll_rate_rad_s", "pitch_rate_rad_s", "yaw_rate_rad_s",
            "airspeed_m_s", "groundspeed_m_s", "climb_rate_m_s", "heading_rad", "throttle_percent",
            "altitude_rel_m", "battery_voltage_v", "battery_current_a", "battery_remaining_percent",
            "gimbal_pitch_rad", "gimbal_yaw_rad",
        };

        /// <summary>A frame as the bridge sends it: in QHOVER on the ground, no battery,
        /// no gimbal. Valid against the schema.</summary>
        private static JObject Frame()
        {
            var fields = new JObject();
            foreach (var name in TelemetryReader.FieldNames)
            {
                JToken value = 0.0;
                if (name.StartsWith("battery_", StringComparison.Ordinal) || name.StartsWith("gimbal_", StringComparison.Ordinal))
                {
                    value = JValue.CreateNull();
                }
                if (name == "throttle_percent")
                {
                    value = 0;
                }
                fields[name] = new JObject { ["value"] = value, ["stale"] = false };
            }
            fields["flight_mode"]["value"] = "QHOVER";
            fields["armed"]["value"] = false;
            fields["vtol_state"]["value"] = "multicopter";
            fields["landed_state"]["value"] = "on_ground";
            return new JObject
            {
                ["type"] = "telemetry",
                ["version"] = 1,
                ["time_monotonic_s"] = 100.0,
                ["time_unix_s"] = 1800000100.0,
                ["source"] = "sitl",
                ["link"] = new JObject { ["connected"] = true, ["lost"] = false, ["heartbeat_age_s"] = 0.2 },
                ["fields"] = fields,
            };
        }

        private static string Text(JObject frame)
        {
            return frame.ToString(Formatting.None);
        }

        private static TelemetryFrame Read(JObject data)
        {
            Assert.That(TelemetryReader.TryParse(Text(data), out var frame, out var error), Is.True, error);
            return frame;
        }

        [Test]
        public void TheFieldsAreTheSchemasFieldsInTheSameOrder()
        {
            var schema = JObject.Parse(File.ReadAllText(Repo.File("interfaces", "telemetry.schema.json")));
            var required = schema["properties"]["fields"]["required"].Select(t => (string)t).ToArray();
            Assert.That(TelemetryReader.FieldNames, Is.EqualTo(required));
        }

        [Test]
        public void EveryRecordedFrameIsReadWithItsValues()
        {
            var path = Repo.File("ground", "cockpit_display", "tests", "fixtures", "sitl_hover_flight.frames.jsonl");
            var lines = File.ReadAllLines(path).Where(line => line.Trim().Length > 0).ToArray();
            Assert.That(lines.Length, Is.EqualTo(128));
            foreach (var line in lines)
            {
                Assert.That(Schemas.TelemetryAccepts(line), Is.True);
                Assert.That(TelemetryReader.TryParse(line, out var frame, out var error), Is.True, error);
                var raw = JObject.Parse(line);
                Assert.That(frame.Fields.AltitudeRelM.Value, Is.EqualTo((double?)raw["fields"]["altitude_rel_m"]["value"]));
                Assert.That(frame.Fields.RollRad.Value, Is.EqualTo((double?)raw["fields"]["roll_rad"]["value"]));
                Assert.That(frame.Fields.FlightMode.Value, Is.EqualTo((string)raw["fields"]["flight_mode"]["value"]));
                Assert.That(frame.Fields.Armed.Value, Is.EqualTo((bool?)raw["fields"]["armed"]["value"]));
                Assert.That(frame.Link.Lost, Is.EqualTo((bool)raw["link"]["lost"]));
            }
        }

        [Test]
        public void AFrameIsReadWithEveryKindOfField()
        {
            var data = Frame();
            data["fields"]["airspeed_m_s"]["value"] = 4.02;
            data["fields"]["gimbal_yaw_rad"] = new JObject { ["value"] = 0.61087, ["stale"] = false };
            data["fields"]["gimbal_pitch_rad"] = new JObject { ["value"] = -0.34907, ["stale"] = true };
            data["fields"]["armed"]["value"] = true;
            data["controls"] = new JObject { ["state"] = "active", ["detail"] = null };
            data["head"] = new JObject { ["state"] = "lost", ["detail"] = "Headset taken off" };
            Assert.That(Schemas.TelemetryAccepts(Text(data)), Is.True);
            var frame = Read(data);
            Assert.That(frame.Source, Is.EqualTo("sitl"));
            Assert.That(frame.Fields.AirspeedMS.Value, Is.EqualTo(4.02));
            Assert.That(frame.Fields.GimbalYawRad.Value, Is.EqualTo(0.61087));
            Assert.That(frame.Fields.GimbalPitchRad.Stale, Is.True);
            Assert.That(frame.Fields.BatteryVoltageV.Value, Is.Null);
            Assert.That(frame.Fields.Armed.Value, Is.True);
            Assert.That(frame.Fields.VtolState.Value, Is.EqualTo("multicopter"));
            Assert.That(frame.Controls.State, Is.EqualTo("active"));
            Assert.That(frame.Head.Detail, Is.EqualTo("Headset taken off"));
            Assert.That(frame.Replay, Is.Null);
        }

        [Test]
        public void AReplayFrameSaysSo()
        {
            var data = Frame();
            data["replay"] = new JObject
            {
                ["log"] = "bridge-20261128T205555Z.jsonl",
                ["position_s"] = 164.2,
                ["duration_s"] = 2037.6,
            };
            Assert.That(Schemas.TelemetryAccepts(Text(data)), Is.True);
            var frame = Read(data);
            Assert.That(frame.Replay.Log, Is.EqualTo("bridge-20261128T205555Z.jsonl"));
            Assert.That(frame.Replay.DurationS, Is.EqualTo(2037.6));
        }

        private static readonly (string Name, Action<JObject> Break)[] Broken =
        {
            ("a missing field", f => ((JObject)f["fields"]).Remove("roll_rad")),
            ("a field without stale", f => ((JObject)f["fields"]["pitch_rad"]).Remove("stale")),
            ("a text value for a number", f => f["fields"]["airspeed_m_s"]["value"] = "fast"),
            ("a number for a flag", f => f["fields"]["armed"]["value"] = 1),
            ("a number for the mode", f => f["fields"]["flight_mode"]["value"] = 18),
            ("stale as a text", f => f["fields"]["heading_rad"]["stale"] = "no"),
            ("no link", f => f.Remove("link")),
            ("link.lost missing", f => ((JObject)f["link"]).Remove("lost")),
            ("an unknown source", f => f["source"] = "replay"),
            ("the wrong type", f => f["type"] = "status"),
            ("another version", f => f["version"] = 2),
            ("a negative time", f => f["time_monotonic_s"] = -1),
            ("a replay key without a log", f => f["replay"] = new JObject { ["position_s"] = 1, ["duration_s"] = 2 }),
            ("an unknown controls state", f => f["controls"] = new JObject { ["state"] = "flying", ["detail"] = null }),
            ("a head key without detail", f => f["head"] = new JObject { ["state"] = "active" }),
            ("a head key that is not an object", f => f["head"] = "active"),
        };

        private static string[] BrokenNames()
        {
            return Broken.Select(b => b.Name).ToArray();
        }

        [TestCaseSource(nameof(BrokenNames))]
        public void BrokenFramesAreRefusedLikeTheSchema(string name)
        {
            var data = Frame();
            Broken.Single(b => b.Name == name).Break(data);
            Assert.That(Schemas.TelemetryAccepts(Text(data)), Is.False, "the schema should refuse it");
            Assert.That(TelemetryReader.TryParse(Text(data), out _, out var error), Is.False);
            Assert.That(error, Is.Not.Empty);
        }

        [Test]
        public void AnotherVersionSaysWhichOne()
        {
            var data = Frame();
            data["version"] = 2;
            TelemetryReader.TryParse(Text(data), out _, out var error);
            Assert.That(error, Is.EqualTo("version is 2, this app reads 1"));
        }

        [Test]
        public void AnotherVersionIsReportedSoTheHudCanAskForAnUpdate()
        {
            var newer = Frame();
            newer["version"] = 2;
            Assert.That(TelemetryReader.TryParse(Text(newer), out _, out _, out var other), Is.False);
            Assert.That(other, Is.EqualTo(2));

            Assert.That(TelemetryReader.TryParse(Text(Frame()), out _, out _, out other), Is.True);
            Assert.That(other, Is.Null);

            var status = Frame();
            status["type"] = "status";
            status["version"] = 2;
            TelemetryReader.TryParse(Text(status), out _, out _, out other);
            Assert.That(other, Is.Null, "only telemetry frames have a frame version");

            var word = Frame();
            word["version"] = "2";
            TelemetryReader.TryParse(Text(word), out _, out _, out other);
            Assert.That(other, Is.Null, "a version that is not a number");

            TelemetryReader.TryParse("not json", out _, out _, out other);
            Assert.That(other, Is.Null);
        }

        [Test]
        public void SomeThingsAreAcceptedOnPurposeThoughTheSchemaDoesNot()
        {
            var cases = new Action<JObject>[]
            {
                f => f["extra"] = true,
                f => f["fields"]["new_field"] = new JObject { ["value"] = 1, ["stale"] = false },
                f => f["fields"]["vtol_state"]["value"] = "tilting",
                f => f["fields"]["heading_rad"]["value"] = 7,
            };
            foreach (var change in cases)
            {
                var data = Frame();
                change(data);
                Assert.That(Schemas.TelemetryAccepts(Text(data)), Is.False);
                Read(data);
            }
            var tilting = Frame();
            tilting["fields"]["vtol_state"]["value"] = "tilting";
            Assert.That(Read(tilting).Fields.VtolState.Value, Is.EqualTo("undefined"));
        }

        [TestCase("not json at all")]
        [TestCase("")]
        [TestCase("[1, 2]")]
        public void OtherMessagesAreRefused(string text)
        {
            Assert.That(TelemetryReader.TryParse(text, out var frame, out var error), Is.False);
            Assert.That(frame, Is.Null);
            Assert.That(error, Is.Not.Empty);
        }

        [Test]
        public void EveryNumberFieldIsRead()
        {
            var data = Frame();
            var expected = 0.5;
            foreach (var name in Numbers)
            {
                data["fields"][name]["value"] = expected;
                expected += 1;
            }
            var f = Read(data).Fields;
            var read = new[]
            {
                f.RollRad, f.PitchRad, f.YawRad, f.RollRateRadS, f.PitchRateRadS, f.YawRateRadS, f.AirspeedMS,
                f.GroundspeedMS, f.ClimbRateMS, f.HeadingRad, f.ThrottlePercent, f.AltitudeRelM, f.BatteryVoltageV,
                f.BatteryCurrentA, f.BatteryRemainingPercent, f.GimbalPitchRad, f.GimbalYawRad,
            };
            Assert.That(read.Select(field => field.Value), Is.EqualTo(Enumerable.Range(0, Numbers.Length).Select(i => (double?)(i + 0.5))));
        }
    }
}
