// The HUD's state: the newest frame, the smoothed values, and what to warn about. The same
// rules as the cockpit display (ground/cockpit_display/src/model.ts), so the headset and the
// cockpit screen always agree on what is live and what is wrong.
//
// The app feeds it what the telemetry connection did and the time. View() turns that into
// what the HUD draws, so the drawing code makes no decisions of its own and the logic is
// tested here, without Unity.

using System.Globalization;

namespace ImmersiveFly.Vr.Core
{
    /// <summary>Timing and thresholds, the same values as the cockpit display's config.ts.</summary>
    public static class HudSettings
    {
        /// <summary>Wait this long before connecting again after the connection closes.</summary>
        public const double ReconnectDelayS = 1;

        /// <summary>Before the first connection, show "Connecting" this long, then "Bridge
        /// offline".</summary>
        public const double ConnectingGraceS = 2;

        /// <summary>The bridge sends 20 frames per second. With no frame for this long, values
        /// turn grey.</summary>
        public const double FeedStaleAfterS = 0.5;

        /// <summary>With no frame for this long, show NO DATA.</summary>
        public const double FeedAlertAfterS = 1.5;

        /// <summary>With no frame for this long, close the connection and open a new one.</summary>
        public const double FeedDeadAfterS = 3;

        /// <summary>Battery colors, from battery_remaining_percent. These are display
        /// thresholds only. The aircraft's own battery failsafe is set in ArduPilot.</summary>
        public const double BatteryLowPercent = 30;

        public const double BatteryCriticalPercent = 15;

        // Smoothing times in seconds (the display's theme.motion).
        public const double AttitudeSmoothS = 0.06;
        public const double HeadingSmoothS = 0.09;
        public const double TapeSmoothS = 0.12;
        public const double CameraSmoothS = 0.1;
    }

    public enum SocketStatus
    {
        Connecting,
        Open,
        Closed,
    }

    public enum BatteryLevel
    {
        Ok,
        Low,
        Critical,
        Unknown,
    }

    public enum AlertLevel
    {
        /// <summary>Neutral, for example connecting.</summary>
        Info,

        /// <summary>Red.</summary>
        Warning,
    }

    public sealed class Alert
    {
        public Alert(AlertLevel level, string title, string detail)
        {
            Level = level;
            Title = title;
            Detail = detail;
        }

        public AlertLevel Level { get; }
        public string Title { get; }
        public string Detail { get; }
    }

    /// <summary>A value to draw. Live is false when it stopped updating: draw it grey.</summary>
    public readonly struct Reading
    {
        public readonly double? Value;
        public readonly bool Live;

        public Reading(double? value, bool live)
        {
            Value = value;
            Live = live;
        }
    }

    /// <summary>The cockpit sticks (M6) or the head tracker (M7, M8), SITL only.</summary>
    public sealed class InputView
    {
        public InputView(string state, bool live)
        {
            State = state;
            Live = live;
        }

        /// <summary>"active": in use. "lost": it stopped (sticks: the radio has control;
        /// head: the camera is centered).</summary>
        public string State { get; }

        /// <summary>false when the frames stopped coming: draw it grey.</summary>
        public bool Live { get; }
    }

    /// <summary>Where the camera gimbal points.</summary>
    public sealed class CameraView
    {
        public CameraView(double yaw, double pitch, bool live)
        {
            Yaw = yaw;
            Pitch = pitch;
            Live = live;
        }

        /// <summary>Radians, smoothed. Left or right of the nose, positive right, -pi to pi.</summary>
        public double Yaw { get; }

        /// <summary>Radians, smoothed. Up or down from the horizon, positive up.</summary>
        public double Pitch { get; }

        /// <summary>false: the gimbal stopped reporting, so draw it grey.</summary>
        public bool Live { get; }
    }

    /// <summary>A recording being played by fly-replay.</summary>
    public sealed class ReplayView
    {
        public ReplayView(string log, double positionS, double durationS)
        {
            Log = log;
            PositionS = positionS;
            DurationS = durationS;
        }

        public string Log { get; }
        public double PositionS { get; }
        public double DurationS { get; }
    }

    /// <summary>Everything the HUD draws, decided.</summary>
    public sealed class HudView
    {
        /// <summary>Radians, smoothed. 0 (level) when unknown.</summary>
        public double Roll;

        public double Pitch;

        /// <summary>false: the attitude is stale or unknown, so the horizon is drawn without
        /// color.</summary>
        public bool AttitudeLive;

        /// <summary>Radians, 0 up to 2 pi.</summary>
        public Reading Heading;

        public Reading Airspeed;
        public Reading Groundspeed;
        public Reading Altitude;
        public Reading Climb;
        public Reading Throttle;
        public Reading BatteryVoltage;
        public Reading BatteryPercent;
        public BatteryLevel BatteryLevel;
        public string Mode;
        public string ModeDetail;
        public bool ModeLive;
        public bool? Armed;
        public bool ArmedLive;
        public string Vtol;
        public string Landed;
        public bool StateLive;

        /// <summary>"sitl" or "vehicle", null before the first frame.</summary>
        public string Source;

        public bool LinkOk;
        public Alert Alert;

        /// <summary>Set when the frames come from a recording. The HUD then says REPLAY.</summary>
        public ReplayView Replay;

        /// <summary>null when fly-controls is off, or the bridge has no cockpit controls.</summary>
        public InputView Controls;

        /// <summary>null when no head tracker runs, or the bridge has no head tracking.</summary>
        public InputView Head;

        /// <summary>null when the vehicle has no camera gimbal, or has not said where it points.</summary>
        public CameraView Camera;

        /// <summary>CONTROLS LOST, shown below the horizon and not in the middle: the
        /// instruments are still live and the pilot needs them. null while the alert in the
        /// middle shows, because that one says nothing on screen is live.</summary>
        public Alert ControlsAlert;
    }

    public sealed class HudModel
    {
        private readonly double _startedAtS;
        private SocketStatus _status = SocketStatus.Connecting;
        private double? _openedAtS;
        private TelemetryFrame _frame;
        private double _frameAtS;
        private double? _wrongVersion;
        private double _lastTickS;

        private readonly Smoother _roll = new Smoother(HudSettings.AttitudeSmoothS, AngleWrap.Pi);
        private readonly Smoother _pitch = new Smoother(HudSettings.AttitudeSmoothS, AngleWrap.Pi);
        private readonly Smoother _heading = new Smoother(HudSettings.HeadingSmoothS, AngleWrap.TwoPi);
        private readonly Smoother _airspeed = new Smoother(HudSettings.TapeSmoothS);
        private readonly Smoother _groundspeed = new Smoother(HudSettings.TapeSmoothS);
        private readonly Smoother _altitude = new Smoother(HudSettings.TapeSmoothS);
        private readonly Smoother _climb = new Smoother(HudSettings.TapeSmoothS);
        private readonly Smoother _throttle = new Smoother(HudSettings.TapeSmoothS);
        private readonly Smoother _cameraYaw = new Smoother(HudSettings.CameraSmoothS, AngleWrap.Pi);
        private readonly Smoother _cameraPitch = new Smoother(HudSettings.CameraSmoothS, AngleWrap.Pi);

        public HudModel(string bridgeUrl, double nowS)
        {
            BridgeUrl = bridgeUrl;
            _startedAtS = nowS;
            _lastTickS = nowS;
        }

        /// <summary>The bridge's WebSocket address, shown in the alerts.</summary>
        public string BridgeUrl { get; }

        /// <summary>Messages that were not usable frames.</summary>
        public int InvalidFrames { get; private set; }

        /// <summary>The reason the last unusable message was refused.</summary>
        public string LastError { get; private set; }

        /// <summary>The newest usable frame, or null before the first.</summary>
        public TelemetryFrame Frame => _frame;

        public void SetStatus(SocketStatus status, double nowS)
        {
            _status = status;
            _openedAtS = status == SocketStatus.Open ? nowS : (double?)null;
        }

        /// <summary>Handle one message from the bridge. Returns false when it was not a
        /// usable frame.</summary>
        public bool Receive(string text, double nowS)
        {
            if (TelemetryReader.TryParse(text, out var frame, out var error, out var otherVersion))
            {
                _frame = frame;
                _frameAtS = nowS;
                _wrongVersion = null;
                return true;
            }
            if (otherVersion != null)
            {
                _wrongVersion = otherVersion;
            }
            InvalidFrames += 1;
            LastError = error;
            return false;
        }

        /// <summary>Move the smoothed values toward the newest frame. Call once per drawn frame.</summary>
        public void Tick(double nowS)
        {
            var dt = nowS - _lastTickS;
            _lastTickS = nowS;
            if (_frame == null)
            {
                return;
            }
            var f = _frame.Fields;
            _roll.Update(f.RollRad.Value, dt);
            _pitch.Update(f.PitchRad.Value, dt);
            _heading.Update(HeadingField(_frame).Value, dt);
            _airspeed.Update(f.AirspeedMS.Value, dt);
            _groundspeed.Update(f.GroundspeedMS.Value, dt);
            _altitude.Update(f.AltitudeRelM.Value, dt);
            _climb.Update(f.ClimbRateMS.Value, dt);
            _throttle.Update(f.ThrottlePercent.Value, dt);
            _cameraYaw.Update(f.GimbalYawRad.Value, dt);
            _cameraPitch.Update(f.GimbalPitchRad.Value, dt);
        }

        public HudView View(double nowS)
        {
            var frame = _frame;
            var f = frame?.Fields;
            var fresh = frame != null && nowS - _frameAtS < HudSettings.FeedStaleAfterS;
            var percent = f?.BatteryRemainingPercent.Value;
            var mode = f?.FlightMode.Value;
            var alert = CurrentAlert(nowS);
            var heading = HeadingField(frame);
            return new HudView
            {
                Roll = _roll.Value ?? 0,
                Pitch = _pitch.Value ?? 0,
                AttitudeLive = f != null && Live(fresh, f.RollRad) && Live(fresh, f.PitchRad),
                Heading = new Reading(_heading.Value, Live(fresh, heading)),
                Airspeed = new Reading(_airspeed.Value, f != null && Live(fresh, f.AirspeedMS)),
                Groundspeed = new Reading(_groundspeed.Value, f != null && Live(fresh, f.GroundspeedMS)),
                Altitude = new Reading(_altitude.Value, f != null && Live(fresh, f.AltitudeRelM)),
                Climb = new Reading(_climb.Value, f != null && Live(fresh, f.ClimbRateMS)),
                Throttle = new Reading(_throttle.Value, f != null && Live(fresh, f.ThrottlePercent)),
                BatteryVoltage = new Reading(f?.BatteryVoltageV.Value, f != null && Live(fresh, f.BatteryVoltageV)),
                BatteryPercent = new Reading(percent, f != null && Live(fresh, f.BatteryRemainingPercent)),
                BatteryLevel = LevelOf(percent),
                Mode = mode,
                ModeDetail = Format.ModeDescription(mode),
                ModeLive = f != null && Live(fresh, f.FlightMode),
                Armed = f?.Armed.Value,
                ArmedLive = f != null && Live(fresh, f.Armed),
                Vtol = Format.VtolText(f?.VtolState.Value),
                Landed = Format.LandedText(f?.LandedState.Value),
                StateLive = f != null && Live(fresh, f.VtolState) && Live(fresh, f.LandedState),
                Source = frame?.Source,
                LinkOk = alert == null && fresh && frame != null && !frame.Link.Lost,
                Alert = alert,
                Replay = frame?.Replay == null
                    ? null
                    : new ReplayView(frame.Replay.Log, frame.Replay.PositionS, frame.Replay.DurationS),
                Controls = InputOf(frame?.Controls, fresh),
                Head = InputOf(frame?.Head, fresh),
                Camera = CameraOf(f, fresh),
                ControlsAlert = alert == null ? ControlsAlertOf(frame) : null,
            };
        }

        private CameraView CameraOf(TelemetryFields f, bool fresh)
        {
            var yaw = _cameraYaw.Value;
            var pitch = _cameraPitch.Value;
            if (f == null || yaw == null || pitch == null)
            {
                return null;
            }
            if (f.GimbalYawRad.Value == null || f.GimbalPitchRad.Value == null)
            {
                return null;
            }
            return new CameraView(yaw.Value, pitch.Value, Live(fresh, f.GimbalYawRad) && Live(fresh, f.GimbalPitchRad));
        }

        private Alert CurrentAlert(double nowS)
        {
            var url = BridgeUrl;
            if (_wrongVersion != null)
            {
                return Warning(
                    "UPDATE NEEDED",
                    "The bridge sends telemetry version " + Number(_wrongVersion.Value) + ". This app reads version "
                    + Number(TelemetryReader.FrameVersion) + ".\nUpdate the older of the two.");
            }
            var frame = _frame;
            if (frame == null)
            {
                if (_status == SocketStatus.Open && _openedAtS != null)
                {
                    var waited = nowS - _openedAtS.Value;
                    if (waited < HudSettings.FeedAlertAfterS)
                    {
                        return Info("CONNECTING", "Connected to " + url);
                    }
                    return Warning("NO DATA", "The bridge at " + url + " has sent nothing for " + Format.Duration(waited) + ".");
                }
                if (nowS - _startedAtS < HudSettings.ConnectingGraceS)
                {
                    return Info("CONNECTING", "Looking for the bridge at " + url);
                }
                return Warning("BRIDGE OFFLINE", "Can't reach the bridge at " + url + ".\nIs it running? Retrying every second.");
            }
            if (_status != SocketStatus.Open)
            {
                return Warning("BRIDGE OFFLINE", "Lost the connection to the bridge at " + url + ".\nRetrying every second.");
            }
            var age = nowS - _frameAtS;
            if (age >= HudSettings.FeedAlertAfterS)
            {
                return Warning("NO DATA", "The bridge has sent nothing for " + Format.Duration(age) + ".");
            }
            var vehicle = frame.Source == "sitl" ? "simulator" : "aircraft";
            var heartbeatAge = frame.Link.HeartbeatAgeS;
            if (!frame.Link.Connected)
            {
                var last = heartbeatAge == null ? string.Empty : "\nLast heartbeat " + Format.Duration(heartbeatAge.Value + age) + " ago.";
                return Warning("LINK LOST", "The bridge has no connection to the " + vehicle + "." + last);
            }
            if (frame.Link.Lost)
            {
                return Warning(
                    "LINK LOST",
                    heartbeatAge == null
                        ? "No heartbeat from the " + vehicle + " yet."
                        : "No heartbeat from the " + vehicle + " for " + Format.Duration(heartbeatAge.Value + age) + ".");
            }
            return null;
        }

        /// <summary>
        /// The heading to draw. ATTITUDE.yaw arrives 20 times per second with decimals,
        /// VFR_HUD.heading 10 times per second in whole degrees. ArduPilot fills both from the
        /// same attitude estimate, so yaw is used when it is there, for smoother motion, and
        /// heading otherwise.
        /// </summary>
        private static NumberField HeadingField(TelemetryFrame frame)
        {
            if (frame == null)
            {
                return new NumberField(null, true);
            }
            var yaw = frame.Fields.YawRad;
            if (yaw.Value != null)
            {
                return new NumberField(Angles.WrapTwoPi(yaw.Value.Value), yaw.Stale);
            }
            return frame.Fields.HeadingRad;
        }

        private static bool Live(bool fresh, NumberField field)
        {
            return fresh && !field.Stale && field.Value != null;
        }

        private static bool Live(bool fresh, TextField field)
        {
            return fresh && !field.Stale && field.Value != null;
        }

        private static bool Live(bool fresh, FlagField field)
        {
            return fresh && !field.Stale && field.Value != null;
        }

        private static InputView InputOf(InputStatus input, bool fresh)
        {
            if (input == null || input.State == "off")
            {
                return null;
            }
            return new InputView(input.State, fresh);
        }

        private static Alert ControlsAlertOf(TelemetryFrame frame)
        {
            var controls = frame?.Controls;
            if (controls == null || controls.State != "lost")
            {
                return null;
            }
            return Warning("CONTROLS LOST", controls.Detail ?? "No stick input.");
        }

        private static BatteryLevel LevelOf(double? percent)
        {
            if (percent == null)
            {
                return BatteryLevel.Unknown;
            }
            if (percent.Value <= HudSettings.BatteryCriticalPercent)
            {
                return BatteryLevel.Critical;
            }
            if (percent.Value <= HudSettings.BatteryLowPercent)
            {
                return BatteryLevel.Low;
            }
            return BatteryLevel.Ok;
        }

        private static string Number(double value)
        {
            return value.ToString(CultureInfo.InvariantCulture);
        }

        private static Alert Warning(string title, string detail)
        {
            return new Alert(AlertLevel.Warning, title, detail);
        }

        private static Alert Info(string title, string detail)
        {
            return new Alert(AlertLevel.Info, title, detail);
        }
    }
}
