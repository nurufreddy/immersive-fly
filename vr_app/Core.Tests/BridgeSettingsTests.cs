// settings.json: where the bridge is. Mistakes are refused with a reason the HUD can show.

using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class BridgeSettingsTests
    {
        [Test]
        public void WithoutAFileTheBridgeIsOnThisComputer()
        {
            var settings = BridgeSettings.Default;
            Assert.That(settings.Host, Is.EqualTo("127.0.0.1"));
            Assert.That(settings.TelemetryUrl, Is.EqualTo("ws://127.0.0.1:8765"));
            Assert.That(settings.HeadPort, Is.EqualTo(8767));
        }

        [Test]
        public void ReadsTheGroundPcsAddress()
        {
            Assert.That(BridgeSettings.TryParse("{\"bridge_host\": \"192.168.1.189\"}", out var settings, out var error), Is.True, error);
            Assert.That(settings.Host, Is.EqualTo("192.168.1.189"));
            Assert.That(settings.TelemetryUrl, Is.EqualTo("ws://192.168.1.189:8765"));
            Assert.That(settings.TelemetryUri.Port, Is.EqualTo(8765));
            Assert.That(settings.HeadPort, Is.EqualTo(8767));
            Assert.That(error, Is.Null);
        }

        [Test]
        public void ReadsOtherPortsAndNamesAndIgnoresSpaces()
        {
            const string json = "{\"bridge_host\": \" groundpc.local \", \"telemetry_port\": 8775, \"head_port\": 8777}";
            Assert.That(BridgeSettings.TryParse(json, out var settings, out var error), Is.True, error);
            Assert.That(settings.Host, Is.EqualTo("groundpc.local"));
            Assert.That(settings.TelemetryUrl, Is.EqualTo("ws://groundpc.local:8775"));
            Assert.That(settings.HeadPort, Is.EqualTo(8777));
        }

        [TestCase("not json", "it is not JSON")]
        [TestCase("[\"192.168.1.189\"]", "it is not a JSON object")]
        [TestCase("{}", "bridge_host is missing")]
        [TestCase("{\"bridge_host\": 192}", "bridge_host is missing")]
        [TestCase("{\"bridge_host\": \"ws://192.168.1.189:8765\"}", "bridge_host must be")]
        [TestCase("{\"bridge_host\": \"192.168.1.189:8765\"}", "bridge_host must be")]
        [TestCase("{\"bridge_host\": \"ground pc\"}", "bridge_host must be")]
        [TestCase("{\"bridge_host\": \"999.168.1.189\"}", "bridge_host must be")]
        [TestCase("{\"bridge_host\": \"192.168.1\"}", "bridge_host must be")]
        [TestCase("{\"bridge_host\": \"\"}", "bridge_host must be")]
        [TestCase("{\"bridge_hots\": \"192.168.1.189\"}", "\"bridge_hots\" is not a setting")]
        [TestCase("{\"bridge_host\": \"192.168.1.189\", \"telemetry_port\": 0}", "telemetry_port must be from 1 to 65535")]
        [TestCase("{\"bridge_host\": \"192.168.1.189\", \"head_port\": 65536}", "head_port must be from 1 to 65535")]
        [TestCase("{\"bridge_host\": \"192.168.1.189\", \"head_port\": 99999999999999999999}", "head_port must be from 1 to 65535")]
        [TestCase("{\"bridge_host\": \"192.168.1.189\", \"telemetry_port\": \"8765\"}", "telemetry_port must be a whole number")]
        [TestCase("{\"bridge_host\": \"192.168.1.189\", \"telemetry_port\": 8765.5}", "telemetry_port must be a whole number")]
        public void RefusesMistakesWithAReason(string json, string reason)
        {
            Assert.That(BridgeSettings.TryParse(json, out var settings, out var error), Is.False);
            Assert.That(settings, Is.Null);
            Assert.That(error, Does.StartWith(reason));
        }

        [Test]
        public void ARefusedFileSaysWhatToWrite()
        {
            BridgeSettings.TryParse("{}", out _, out var error);
            Assert.That(error, Does.Contain("\"bridge_host\": \"192.168.1.189\""));
        }
    }
}
