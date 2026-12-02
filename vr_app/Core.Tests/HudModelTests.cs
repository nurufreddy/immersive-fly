// What the HUD shows and warns about, the same cases as the cockpit display
// (ground/cockpit_display/tests/model.test.ts), plus the recorded SITL flight.

using System;
using System.IO;
using System.Linq;
using Newtonsoft.Json.Linq;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class HudModelTests
    {
        private const string Url = "ws://127.0.0.1:8765";

        private static double Deg(double degrees)
        {
            return UnityMath.Rad(degrees);
        }

        /// <summary>A model with an open connection and one frame received at time t.</summary>
        private static HudModel LiveModel(double t = 1, JObject frame = null)
        {
            var model = new HudModel(Url, 0);
            model.SetStatus(SocketStatus.Open, 0.5);
            Assert.That(model.Receive((frame ?? Frames.Make()).Text(), t), Is.True);
            model.Tick(t);
            return model;
        }

        [Test]
        public void SaysConnectingThenBridgeOfflineWhenTheBridgeDoesNotAnswer()
        {
            var model = new HudModel(Url, 0);
            model.SetStatus(SocketStatus.Connecting, 0);
            Assert.That(model.View(0.5).Alert.Title, Is.EqualTo("CONNECTING"));
            model.SetStatus(SocketStatus.Closed, 0.6);
            Assert.That(model.View(1.5).Alert.Title, Is.EqualTo("CONNECTING"));
            var offline = model.View(HudSettings.ConnectingGraceS + 0.1).Alert;
            Assert.That(offline.Title, Is.EqualTo("BRIDGE OFFLINE"));
            Assert.That(offline.Level, Is.EqualTo(AlertLevel.Warning));
            Assert.That(offline.Detail, Does.Contain(Url));
        }

        [Test]
        public void SaysNoDataWhenTheConnectionIsOpenButNothingArrives()
        {
            var model = new HudModel(Url, 0);
            model.SetStatus(SocketStatus.Open, 0.2);
            Assert.That(model.View(0.5).Alert.Title, Is.EqualTo("CONNECTING"));
            Assert.That(model.View(0.2 + HudSettings.FeedAlertAfterS + 0.1).Alert.Title, Is.EqualTo("NO DATA"));
        }

        [Test]
        public void ShowsUnknownValuesAsUnknownAndNotLive()
        {
            var view = new HudModel(Url, 0).View(0.1);
            Assert.That(view.Airspeed.Value, Is.Null);
            Assert.That(view.Airspeed.Live, Is.False);
            Assert.That(view.Mode, Is.Null);
            Assert.That(view.Armed, Is.Null);
            Assert.That(view.AttitudeLive, Is.False);
            Assert.That(view.LinkOk, Is.False);
            Assert.That(view.Camera, Is.Null);
        }

        [Test]
        public void ALiveFrameShowsNoAlertAndItsValuesAreLive()
        {
            var view = LiveModel(1, Frames.Make().With("altitude_rel_m", 8.6).With("armed", true)).View(1.05);
            Assert.That(view.Alert, Is.Null);
            Assert.That(view.LinkOk, Is.True);
            Assert.That(view.Altitude.Value, Is.EqualTo(8.6));
            Assert.That(view.Altitude.Live, Is.True);
            Assert.That(view.Armed, Is.True);
            Assert.That(view.ArmedLive, Is.True);
            Assert.That(view.AttitudeLive, Is.True);
            Assert.That(view.Mode, Is.EqualTo("QHOVER"));
            Assert.That(view.ModeDetail, Is.EqualTo("Hover, holds altitude"));
            Assert.That(view.Vtol, Is.EqualTo("Multicopter"));
            Assert.That(view.Landed, Is.EqualTo("On ground"));
            Assert.That(view.Source, Is.EqualTo("sitl"));
        }

        [Test]
        public void GreysOutOnlyTheFieldThatWentStale()
        {
            var view = LiveModel(1, Frames.Make().Stale("airspeed_m_s")).View(1.05);
            Assert.That(view.Airspeed.Live, Is.False);
            Assert.That(view.Altitude.Live, Is.True);
        }

        [Test]
        public void GreysOutEverythingWhenFramesStopThenSaysNoData()
        {
            var model = LiveModel(1);
            Assert.That(model.View(1 + HudSettings.FeedStaleAfterS - 0.1).Altitude.Live, Is.True);
            var quiet = model.View(1 + HudSettings.FeedStaleAfterS + 0.1);
            Assert.That(quiet.Altitude.Live, Is.False);
            Assert.That(quiet.Alert, Is.Null);
            var alert = model.View(1 + HudSettings.FeedAlertAfterS + 0.5).Alert;
            Assert.That(alert.Title, Is.EqualTo("NO DATA"));
            Assert.That(alert.Detail, Does.Contain("2.0 s"));
        }

        [Test]
        public void SaysBridgeOfflineWhenTheConnectionToTheBridgeCloses()
        {
            var model = LiveModel(1);
            model.SetStatus(SocketStatus.Closed, 1.2);
            var alert = model.View(1.3).Alert;
            Assert.That(alert.Title, Is.EqualTo("BRIDGE OFFLINE"));
            Assert.That(alert.Detail, Does.Contain("Lost the connection"));
        }

        [Test]
        public void SaysLinkLostWhenTheBridgeHasNoConnectionToTheVehicle()
        {
            var frame = Frames.Make();
            frame["link"] = new JObject { ["connected"] = false, ["lost"] = true, ["heartbeat_age_s"] = 3 };
            var view = LiveModel(1, frame).View(1.2);
            Assert.That(view.Alert.Title, Is.EqualTo("LINK LOST"));
            Assert.That(view.Alert.Detail, Does.Contain("no connection to the simulator"));
            Assert.That(view.Alert.Detail, Does.Contain("Last heartbeat 3.2 s ago."));
            Assert.That(view.LinkOk, Is.False);
        }

        [Test]
        public void SaysLinkLostWhenHeartbeatsStoppedCountingUpBetweenFrames()
        {
            var frame = Frames.Make();
            frame["link"] = new JObject { ["connected"] = true, ["lost"] = true, ["heartbeat_age_s"] = 2.5 };
            var model = LiveModel(10, frame);
            Assert.That(model.View(10).Alert.Detail, Is.EqualTo("No heartbeat from the simulator for 2.5 s."));
            Assert.That(model.View(10.4).Alert.Detail, Is.EqualTo("No heartbeat from the simulator for 2.9 s."));
        }

        [Test]
        public void NamesTheRealAircraftWhenThatIsTheSource()
        {
            var frame = Frames.Make();
            frame["source"] = "vehicle";
            frame["link"] = new JObject { ["connected"] = true, ["lost"] = true, ["heartbeat_age_s"] = null };
            Assert.That(LiveModel(1, frame).View(1).Alert.Detail, Is.EqualTo("No heartbeat from the aircraft yet."));
        }

        [Test]
        public void CountsMessagesThatAreNotFramesAndKeepsTheLastGoodFrame()
        {
            var model = LiveModel(1, Frames.Make().With("altitude_rel_m", 5));
            Assert.That(model.Receive("{oops", 1.1), Is.False);
            Assert.That(model.InvalidFrames, Is.EqualTo(1));
            Assert.That(model.LastError, Is.EqualTo("not JSON"));
            Assert.That(model.View(1.2).Altitude.Value, Is.EqualTo(5));
        }

        [Test]
        public void AsksForAnUpdateWhenTheBridgeSendsAnotherFrameVersion()
        {
            var model = new HudModel(Url, 0);
            model.SetStatus(SocketStatus.Open, 0);
            var frame = Frames.Make();
            frame["version"] = 2;
            Assert.That(model.Receive(frame.Text(), 0.1), Is.False);
            var alert = model.View(0.2).Alert;
            Assert.That(alert.Title, Is.EqualTo("UPDATE NEEDED"));
            Assert.That(alert.Detail, Does.Contain("version 2"));
            Assert.That(alert.Detail, Does.Contain("version 1"));
            model.Receive(Frames.Make().Text(), 0.3);
            Assert.That(model.View(0.35).Alert, Is.Null);
        }

        [TestCase(null, BatteryLevel.Unknown)]
        [TestCase(80.0, BatteryLevel.Ok)]
        [TestCase(31.0, BatteryLevel.Ok)]
        [TestCase(30.0, BatteryLevel.Low)]
        [TestCase(15.0, BatteryLevel.Critical)]
        [TestCase(0.0, BatteryLevel.Critical)]
        public void ColorsTheBatteryByWhatIsLeft(double? percent, BatteryLevel level)
        {
            var frame = Frames.Make().With("battery_remaining_percent", percent == null ? null : (JToken)percent.Value);
            Assert.That(LiveModel(1, frame).View(1).BatteryLevel, Is.EqualTo(level));
        }

        [Test]
        public void GlidesBetweenFramesTowardTheNewestValue()
        {
            var model = new HudModel(Url, 0);
            model.SetStatus(SocketStatus.Open, 0);
            model.Receive(Frames.Make().With("airspeed_m_s", 10).Text(), 0);
            model.Tick(0);
            model.Receive(Frames.Make().With("airspeed_m_s", 20).Text(), 0.05);
            model.Tick(0.066);
            var between = model.View(0.066).Airspeed.Value ?? 0;
            Assert.That(between, Is.GreaterThan(10));
            Assert.That(between, Is.LessThan(20));
            for (var t = 0.083; t < 1; t += 1.0 / 60)
            {
                model.Tick(t);
            }
            Assert.That(model.View(1).Airspeed.Value, Is.EqualTo(20).Within(0.05));
        }

        [Test]
        public void UsesThe20HzYawForTheHeadingAndVfrHudHeadingWithoutIt()
        {
            var withYaw = LiveModel(1, Frames.Make().With("yaw_rad", Deg(-4)).With("heading_rad", Deg(355))).View(1);
            Assert.That(withYaw.Heading.Value, Is.EqualTo(Angles.WrapTwoPi(Deg(-4))).Within(1e-9));
            var noYaw = LiveModel(1, Frames.Make().With("yaw_rad", null).With("heading_rad", Deg(120))).View(1);
            Assert.That(noYaw.Heading.Value, Is.EqualTo(Deg(120)).Within(1e-9));
        }

        [Test]
        public void ShowsWhereTheCameraPointsWhenTheVehicleHasAGimbal()
        {
            var view = LiveModel(1, Frames.Make().With("gimbal_yaw_rad", 0.61087).With("gimbal_pitch_rad", -0.34907)).View(1);
            Assert.That(view.Camera, Is.Not.Null);
            Assert.That(view.Camera.Yaw, Is.EqualTo(0.61087).Within(1e-9));
            Assert.That(view.Camera.Pitch, Is.EqualTo(-0.34907).Within(1e-9));
            Assert.That(view.Camera.Live, Is.True);
            Assert.That(LiveModel(1).View(1).Camera, Is.Null);
        }

        [Test]
        public void ShowsTheSticksAndTheHeadTrackerWhileTheyRun()
        {
            var frame = Frames.Make();
            frame["controls"] = new JObject { ["state"] = "lost", ["detail"] = "No stick input for 0.5 s." };
            frame["head"] = new JObject { ["state"] = "active", ["detail"] = null };
            var view = LiveModel(1, frame).View(1);
            Assert.That(view.Head.State, Is.EqualTo("active"));
            Assert.That(view.Head.Live, Is.True);
            Assert.That(view.Controls.State, Is.EqualTo("lost"));
            Assert.That(view.ControlsAlert.Title, Is.EqualTo("CONTROLS LOST"));
            Assert.That(view.ControlsAlert.Detail, Is.EqualTo("No stick input for 0.5 s."));

            frame["controls"] = new JObject { ["state"] = "off", ["detail"] = null };
            frame.Remove("head");
            view = LiveModel(1, frame).View(1);
            Assert.That(view.Controls, Is.Null);
            Assert.That(view.Head, Is.Null);
            Assert.That(view.ControlsAlert, Is.Null);
        }

        [Test]
        public void SaysWhenTheFramesComeFromARecording()
        {
            var frame = Frames.Make();
            frame["replay"] = new JObject { ["log"] = "bridge-20261128T205555Z.jsonl", ["position_s"] = 83.9, ["duration_s"] = 2037.6 };
            var view = LiveModel(1, frame).View(1);
            Assert.That(view.Replay.Log, Is.EqualTo("bridge-20261128T205555Z.jsonl"));
            Assert.That(view.Replay.PositionS, Is.EqualTo(83.9));
            Assert.That(view.Replay.DurationS, Is.EqualTo(2037.6));
        }

        [Test]
        public void PlaysTheRecordedSitlFlightWithTheRightStatesAndEndsWithLinkLost()
        {
            var lines = File.ReadAllLines(Repo.File("ground", "cockpit_display", "tests", "fixtures", "sitl_hover_flight.frames.jsonl"))
                .Where(line => line.Trim().Length > 0)
                .ToArray();
            var first = (double)JObject.Parse(lines[0])["time_monotonic_s"];
            var model = new HudModel(Url, 0);
            model.SetStatus(SocketStatus.Open, 0);
            var sawArmed = false;
            var sawLinkLost = false;
            double maxBank = 0;
            foreach (var line in lines)
            {
                var t = (double)JObject.Parse(line)["time_monotonic_s"] - first;
                Assert.That(model.Receive(line, t), Is.True);
                model.Tick(t);
                var view = model.View(t);
                sawArmed |= view.Armed == true && view.Alert == null;
                sawLinkLost |= view.Alert?.Title == "LINK LOST";
                maxBank = Math.Max(maxBank, Math.Abs(view.Roll));
                Assert.That(view.Mode, Is.EqualTo("QHOVER"));
            }
            Assert.That(sawArmed, Is.True);
            Assert.That(sawLinkLost, Is.True);
            Assert.That(maxBank, Is.GreaterThan(Deg(12)));
            Assert.That(model.InvalidFrames, Is.EqualTo(0));
        }
    }
}
