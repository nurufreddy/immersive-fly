// The header of each camera picture (X-Fly-Frame): what fly-video sends is read, checked
// against interfaces/video.schema.json too, and anything else is refused with a reason.

using System;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class VideoFramesTests
    {
        private const double Close = 1e-9;

        /// <summary>A real header from fly-video's simulated camera (interfaces/README.md):
        /// the plane on the pad facing 355.7 degrees, the camera centered.</summary>
        public const string Real =
            "{\"type\":\"video_frame\",\"version\":1,\"session\":\"3f784d863134daf0\",\"sequence\":183,"
            + "\"time_unix_s\":1797727592.714,\"source\":\"sim\",\"width\":960,\"height\":540,\"fov_h_rad\":1.11701,"
            + "\"camera\":{\"yaw_rad\":6.20856,\"pitch_rad\":0.0,\"roll_rad\":0.0},\"telemetry_time_unix_s\":1797727592.661}";

        /// <summary>The test pattern: no camera direction.</summary>
        public const string TestPattern =
            "{\"type\":\"video_frame\",\"version\":1,\"session\":\"3f784d863134daf0\",\"sequence\":7,"
            + "\"time_unix_s\":1797727592.714,\"source\":\"test\",\"width\":960,\"height\":540,\"fov_h_rad\":1.11701,"
            + "\"camera\":null,\"telemetry_time_unix_s\":null}";

        private static VideoFrameHeader Read(string json)
        {
            Assert.That(VideoFrameReader.TryParse(json, out var header, out var error), Is.True, error);
            Assert.That(error, Is.Null);
            return header;
        }

        private static string Refused(string json)
        {
            Assert.That(VideoFrameReader.TryParse(json, out var header, out var error), Is.False);
            Assert.That(header, Is.Null);
            Assert.That(error, Is.Not.Empty);
            return error;
        }

        [Test]
        public void ReadsARealHeaderFromFlyVideo()
        {
            Assert.That(Schemas.VideoAccepts(Real), Is.True);
            var header = Read(Real);
            Assert.That(header.Session, Is.EqualTo("3f784d863134daf0"));
            Assert.That(header.Sequence, Is.EqualTo(183));
            Assert.That(header.TimeUnixS, Is.EqualTo(1797727592.714).Within(1e-6));
            Assert.That(header.Source, Is.EqualTo("sim"));
            Assert.That(header.Width, Is.EqualTo(960));
            Assert.That(header.Height, Is.EqualTo(540));
            Assert.That(header.FovHRad, Is.EqualTo(1.11701).Within(Close));
            Assert.That(header.Camera, Is.Not.Null);
            Assert.That(header.Camera.Value.YawRad, Is.EqualTo(6.20856).Within(Close));
            Assert.That(header.Camera.Value.PitchRad, Is.EqualTo(0));
            Assert.That(header.Camera.Value.RollRad, Is.EqualTo(0));
            Assert.That(header.TelemetryTimeUnixS, Is.EqualTo(1797727592.661).Within(1e-6));
        }

        [Test]
        public void ReadsAPictureWithoutACameraDirection()
        {
            Assert.That(Schemas.VideoAccepts(TestPattern), Is.True);
            var header = Read(TestPattern);
            Assert.That(header.Source, Is.EqualTo("test"));
            Assert.That(header.Camera, Is.Null);
            Assert.That(header.TelemetryTimeUnixS, Is.Null);
        }

        [Test]
        public void IsALittleMoreLenientThanTheSchema()
        {
            // An unknown key and a new source: the schema refuses both, the app shows the
            // picture, so a small change in fly-video does not blank the video.
            var json = Real.Replace("\"source\":\"sim\"", "\"source\":\"siyi_a8\",\"exposure_s\":0.01");
            Assert.That(Schemas.VideoAccepts(json), Is.False);
            var header = Read(json);
            Assert.That(header.Source, Is.EqualTo("siyi_a8"));
        }

        [Test]
        public void WrapsTheCameraYawIntoOneTurn()
        {
            var header = Read(Real.Replace("\"yaw_rad\":6.20856", "\"yaw_rad\":-0.5"));
            Assert.That(header.Camera.Value.YawRad, Is.EqualTo(2 * Math.PI - 0.5).Within(Close));
        }

        [Test]
        public void AcceptsWholeNumbersWrittenWithADecimalPoint()
        {
            // JSON Schema counts 960.0 as a whole number, so the app does too.
            var json = Real.Replace("\"width\":960", "\"width\":960.0").Replace("\"sequence\":183", "\"sequence\":183.0");
            Assert.That(Schemas.VideoAccepts(json), Is.True);
            var header = Read(json);
            Assert.That(header.Width, Is.EqualTo(960));
            Assert.That(header.Sequence, Is.EqualTo(183));
        }

        [Test]
        public void RefusesASequenceTooLargeToCount()
        {
            // The schema has no upper limit, but no run of fly-video gets anywhere near this.
            Assert.That(Refused(Real.Replace("\"sequence\":183", "\"sequence\":99999999999999999999")), Does.StartWith("sequence"));
        }

        [Test]
        public void SaysWhenTheHeaderIsMissing()
        {
            Assert.That(Refused(null), Is.EqualTo("the picture came without an X-Fly-Frame header"));
            Assert.That(Refused(""), Is.EqualTo("the picture came without an X-Fly-Frame header"));
        }

        [Test]
        public void SaysWhichVersionCameAndWhichOneTheAppReads()
        {
            Assert.That(Refused(Real.Replace("\"version\":1", "\"version\":2")), Is.EqualTo("version is 2, this app reads version 1"));
        }

        [TestCase("not json", "the header is not JSON")]
        [TestCase("[1, 2]", "the header is not a JSON object")]
        [TestCase("{\"type\":\"telemetry\"}", "type is not \"video_frame\"")]
        public void RefusesWhatIsNotAHeader(string json, string reason)
        {
            Assert.That(Refused(json), Is.EqualTo(reason));
        }

        [Test]
        public void RefusesJsonNestedTooDeeplyWithoutThrowing()
        {
            Assert.That(Refused(new string('[', 100_000)), Is.EqualTo("the header is not JSON"));
        }

        // Each case breaks one part of the real header. The schema refuses it too.
        [TestCase("\"session\":\"3f784d863134daf0\"", "\"session\":\"\"", "session")]
        [TestCase("\"session\":\"3f784d863134daf0\"", "\"session\":7", "session")]
        [TestCase("\"sequence\":183", "\"sequence\":0", "sequence")]
        [TestCase("\"sequence\":183", "\"sequence\":183.5", "sequence")]
        [TestCase("\"time_unix_s\":1797727592.714", "\"time_unix_s\":-1", "time_unix_s")]
        [TestCase("\"time_unix_s\":1797727592.714", "\"time_unix_s\":\"now\"", "time_unix_s")]
        [TestCase("\"source\":\"sim\"", "\"source\":\"\"", "source")]
        [TestCase("\"source\":\"sim\"", "\"source\":null", "source")]
        [TestCase("\"width\":960", "\"width\":0", "width")]
        [TestCase("\"height\":540", "\"height\":-540", "height")]
        [TestCase("\"fov_h_rad\":1.11701", "\"fov_h_rad\":0", "fov_h_rad")]
        [TestCase("\"fov_h_rad\":1.11701", "\"fov_h_rad\":3.15", "fov_h_rad")]
        [TestCase("\"camera\":{\"yaw_rad\":6.20856,\"pitch_rad\":0.0,\"roll_rad\":0.0}", "\"camera\":{\"yaw_rad\":6.20856,\"pitch_rad\":0.0}", "camera")]
        [TestCase("\"camera\":{\"yaw_rad\":6.20856,\"pitch_rad\":0.0,\"roll_rad\":0.0}", "\"camera\":{\"yaw_rad\":\"north\",\"pitch_rad\":0.0,\"roll_rad\":0.0}", "camera")]
        [TestCase("\"camera\":{\"yaw_rad\":6.20856,\"pitch_rad\":0.0,\"roll_rad\":0.0}", "\"camera\":[6.2, 0, 0]", "camera")]
        [TestCase("\"telemetry_time_unix_s\":1797727592.661", "\"telemetry_time_unix_s\":\"then\"", "telemetry_time_unix_s")]
        public void RefusesABrokenPartWithItsName(string part, string broken, string name)
        {
            Assert.That(Real, Does.Contain(part));
            var json = Real.Replace(part, broken);
            Assert.That(Schemas.VideoAccepts(json), Is.False, "the schema refuses it too");
            Assert.That(Refused(json), Does.StartWith(name));
        }

        [TestCase("\"session\":\"3f784d863134daf0\",")]
        [TestCase("\"sequence\":183,")]
        [TestCase("\"time_unix_s\":1797727592.714,")]
        [TestCase("\"source\":\"sim\",")]
        [TestCase("\"width\":960,")]
        [TestCase("\"height\":540,")]
        [TestCase("\"fov_h_rad\":1.11701,")]
        [TestCase("\"camera\":{\"yaw_rad\":6.20856,\"pitch_rad\":0.0,\"roll_rad\":0.0},")]
        [TestCase(",\"telemetry_time_unix_s\":1797727592.661")]
        public void RefusesAHeaderWithoutARequiredPart(string part)
        {
            Assert.That(Real, Does.Contain(part));
            var json = Real.Replace(part, string.Empty);
            Assert.That(Schemas.VideoAccepts(json), Is.False, "the schema refuses it too");
            Refused(json);
        }

        [TestCase("\"fov_h_rad\":1.11701", "\"fov_h_rad\":NaN")]
        [TestCase("\"yaw_rad\":6.20856", "\"yaw_rad\":Infinity")]
        [TestCase("\"pitch_rad\":0.0", "\"pitch_rad\":-Infinity")]
        public void RefusesNumbersThatAreNotFinite(string part, string broken)
        {
            // Not JSON at all, but the JSON reader in the app accepts NaN and Infinity, and
            // they must not reach the panel's position or size.
            Refused(Real.Replace(part, broken));
        }
    }
}
