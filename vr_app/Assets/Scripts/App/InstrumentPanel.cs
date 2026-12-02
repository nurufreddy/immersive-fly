// The instruments, fixed in the cockpit like a dashboard: a little below straight ahead, so
// they stay in the same place in both views. The same information as the cockpit display's
// HUD, decided by the same model (Core/HudModel.cs): grey when a value stopped updating, red
// for warnings, and the alerts word for word.
//
// The layout is built in code (Ui.cs), in millimeters.

using ImmersiveFly.Vr.Core;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace ImmersiveFly.Vr.App
{
    [DefaultExecutionOrder(10)]
    public sealed class InstrumentPanel : MonoBehaviour
    {
        // How far the horizon moves for one degree of pitch, in mm.
        private const float MmPerDegree = 3.5f;
        private static readonly Vector2 Size = new Vector2(900, 380);

        [SerializeField]
        private CockpitApp app;

        [SerializeField]
        private HeadTracking headTracking;

        private TextMeshProUGUI _alert;
        private TextMeshProUGUI _mode;
        private TextMeshProUGUI _chips;
        private TextMeshProUGUI _state;
        private TextMeshProUGUI _link;
        private TextMeshProUGUI _airspeed;
        private TextMeshProUGUI _groundspeed;
        private TextMeshProUGUI _altitude;
        private TextMeshProUGUI _climb;
        private TextMeshProUGUI _heading;
        private TextMeshProUGUI _battery;
        private TextMeshProUGUI _throttle;
        private TextMeshProUGUI _inputs;
        private TextMeshProUGUI _viewLabel;
        private RectTransform _roll;
        private RectTransform _pitch;
        private Image _sky;
        private Image _ground;

        /// <summary>The view button: touch it with a fingertip to switch views (ViewSwitch).</summary>
        public RectTransform ViewButton { get; private set; }

        private void Awake()
        {
            var canvas = Ui.Canvas(transform, "Instruments", Size);
            Ui.Box(canvas, "Backing", Vector2.zero, Size, Palette.Panel);

            _alert = Ui.Text(canvas, "Alert", new Vector2(0, 168), new Vector2(860, 30), 20, TextAlignmentOptions.Center, FontStyles.Bold);
            _mode = Ui.Text(canvas, "Mode", new Vector2(-170, 130), new Vector2(520, 44), 34, TextAlignmentOptions.MidlineLeft, FontStyles.Bold);
            _chips = Ui.Text(canvas, "Chips", new Vector2(250, 130), new Vector2(360, 44), 24, TextAlignmentOptions.MidlineRight, FontStyles.Bold);
            _state = Ui.Text(canvas, "State", new Vector2(-170, 95), new Vector2(520, 28), 18, TextAlignmentOptions.MidlineLeft);
            _link = Ui.Text(canvas, "Link", new Vector2(250, 95), new Vector2(360, 28), 18, TextAlignmentOptions.MidlineRight, FontStyles.Bold);

            var airspeedLabel = Ui.Text(canvas, "AirspeedLabel", new Vector2(-310, 55), new Vector2(240, 22), 16, TextAlignmentOptions.MidlineLeft);
            Ui.Show(airspeedLabel, "AIRSPEED  m/s", Palette.Secondary);
            _airspeed = Ui.Text(canvas, "Airspeed", new Vector2(-310, 12), new Vector2(240, 60), 52, TextAlignmentOptions.MidlineLeft, FontStyles.Bold);
            _groundspeed = Ui.Text(canvas, "Groundspeed", new Vector2(-310, -38), new Vector2(240, 26), 18, TextAlignmentOptions.MidlineLeft);
            var altitudeLabel = Ui.Text(canvas, "AltitudeLabel", new Vector2(310, 55), new Vector2(240, 22), 16, TextAlignmentOptions.MidlineRight);
            Ui.Show(altitudeLabel, "ALTITUDE  m", Palette.Secondary);
            _altitude = Ui.Text(canvas, "Altitude", new Vector2(310, 12), new Vector2(240, 60), 52, TextAlignmentOptions.MidlineRight, FontStyles.Bold);
            _climb = Ui.Text(canvas, "Climb", new Vector2(310, -38), new Vector2(240, 26), 18, TextAlignmentOptions.MidlineRight);

            BuildAttitude(canvas, new Vector2(0, 0), 170);
            _heading = Ui.Text(canvas, "Heading", new Vector2(0, -105), new Vector2(200, 30), 22, TextAlignmentOptions.Center, FontStyles.Bold);
            _battery = Ui.Text(canvas, "Battery", new Vector2(-310, -95), new Vector2(240, 28), 20, TextAlignmentOptions.MidlineLeft);
            _throttle = Ui.Text(canvas, "Throttle", new Vector2(310, -95), new Vector2(240, 28), 20, TextAlignmentOptions.MidlineRight);
            _inputs = Ui.Text(canvas, "Inputs", new Vector2(-110, -150), new Vector2(640, 30), 18, TextAlignmentOptions.MidlineLeft);

            var button = Ui.Box(canvas, "ViewButton", new Vector2(330, -150), new Vector2(200, 52), Palette.PanelEdge);
            ViewButton = button.rectTransform;
            _viewLabel = Ui.Text(ViewButton, "Label", Vector2.zero, new Vector2(200, 52), 18, TextAlignmentOptions.Center, FontStyles.Bold);
            ShowViewButton("LOCAL VIEW");
        }

        /// <summary>Label the view button with the view it switches to.</summary>
        public void ShowViewButton(string label)
        {
            if (_viewLabel != null)
            {
                Ui.Show(_viewLabel, label, Palette.Primary);
            }
        }

        private void Update()
        {
            var view = app.View;
            ShowAlert(view);

            var mode = view.Mode ?? Format.Unknown;
            var detail = view.ModeDetail == null ? string.Empty : "  <size=55%><color=#" + Hex(Palette.Secondary) + ">" + view.ModeDetail + "</color></size>";
            Ui.Show(_mode, mode + detail, Palette.Live(view.ModeLive));
            Ui.Show(_chips, Chips(view), Palette.Primary);
            var state = (view.Vtol ?? string.Empty) + (view.Vtol != null && view.Landed != null ? "  ·  " : string.Empty) + (view.Landed ?? string.Empty);
            Ui.Show(_state, state, view.StateLive ? Palette.Secondary : Palette.Stale);
            Ui.Show(_link, view.LinkOk ? "LINK OK" : "NO LINK", view.LinkOk ? Palette.Ok : Palette.Warning);

            Ui.Show(_airspeed, Readout(view.Airspeed.Value), Palette.Live(view.Airspeed.Live));
            Ui.Show(_groundspeed, "GROUND  " + Format.OneDecimal(view.Groundspeed.Value) + " m/s", view.Groundspeed.Live ? Palette.Secondary : Palette.Stale);
            Ui.Show(_altitude, Readout(view.Altitude.Value), Palette.Live(view.Altitude.Live));
            Ui.Show(_climb, "CLIMB  " + Format.Signed(view.Climb.Value) + " m/s", view.Climb.Live ? Palette.Secondary : Palette.Stale);
            Ui.Show(_heading, "HDG " + Format.Heading(view.Heading.Value) + "°", Palette.Live(view.Heading.Live));
            Ui.Show(_battery, Battery(view), BatteryColor(view));
            Ui.Show(_throttle, "THROTTLE  " + Format.Percent(view.Throttle.Value), view.Throttle.Live ? Palette.Secondary : Palette.Stale);
            Ui.Show(_inputs, Inputs(view), Palette.Primary);

            _roll.localRotation = Quaternion.Euler(0, 0, (float)Format.Degrees(view.Roll));
            _pitch.anchoredPosition = new Vector2(0, -(float)Format.Degrees(view.Pitch) * MmPerDegree);
            _sky.color = view.AttitudeLive ? Palette.Sky : Palette.SkyStale;
            _ground.color = view.AttitudeLive ? Palette.Ground : Palette.GroundStale;
        }

        private void ShowAlert(HudView view)
        {
            // The middle alert first (nothing on screen is live), then CONTROLS LOST, then
            // problems of this app: settings.json and head packets.
            var alert = view.Alert ?? view.ControlsAlert;
            if (alert != null)
            {
                var color = alert.Level == AlertLevel.Warning ? Palette.Warning : Palette.Info;
                Ui.Show(_alert, alert.Title + "  " + alert.Detail.Replace('\n', ' '), color);
                return;
            }
            var problem = app.SettingsProblem ?? (headTracking != null ? headTracking.Problem : null);
            Ui.Show(_alert, problem ?? string.Empty, Palette.Caution);
        }

        private static string Readout(double? value)
        {
            var readout = Format.Readout(value);
            return readout.Whole + "<size=60%>" + readout.Fraction + "</size>";
        }

        private static string Chips(HudView view)
        {
            var armed = view.Armed == true
                ? Colored("ARMED", view.ArmedLive ? Palette.Ok : Palette.Stale)
                : Colored(view.Armed == false ? "DISARMED" : Format.Unknown, view.ArmedLive ? Palette.Secondary : Palette.Stale);
            if (view.Replay != null)
            {
                return armed + "   " + Colored("REPLAY " + Format.Clock(view.Replay.PositionS) + " / " + Format.Clock(view.Replay.DurationS), Palette.Info);
            }
            if (view.Source == "sitl")
            {
                return armed + "   " + Colored("SIMULATOR", Palette.Info);
            }
            return view.Source == "vehicle" ? armed + "   " + Colored("AIRCRAFT", Palette.Caution) : armed;
        }

        private static string Battery(HudView view)
        {
            var volts = view.BatteryVoltage.Value == null ? Format.Unknown : Format.OneDecimal(view.BatteryVoltage.Value) + " V";
            return "BATTERY  " + volts + "  " + Format.Percent(view.BatteryPercent.Value);
        }

        private static Color BatteryColor(HudView view)
        {
            if (!view.BatteryPercent.Live && !view.BatteryVoltage.Live)
            {
                return Palette.Stale;
            }
            switch (view.BatteryLevel)
            {
                case BatteryLevel.Critical:
                    return Palette.Warning;
                case BatteryLevel.Low:
                    return Palette.Caution;
                default:
                    return Palette.Secondary;
            }
        }

        private static string Inputs(HudView view)
        {
            var parts = "HEAD " + InputState(view.Head) + "   STICKS " + InputState(view.Controls);
            if (view.Camera != null)
            {
                parts += "   CAMERA " + Colored(Format.CameraText(view.Camera.Yaw, view.Camera.Pitch), view.Camera.Live ? Palette.Info : Palette.Stale);
            }
            return parts;
        }

        private static string InputState(InputView input)
        {
            if (input == null)
            {
                return Colored("off", Palette.Stale);
            }
            if (!input.Live)
            {
                return Colored(input.State, Palette.Stale);
            }
            return Colored(input.State, input.State == "active" ? Palette.Ok : Palette.Warning);
        }

        private static string Colored(string text, Color color)
        {
            return "<color=#" + Hex(color) + ">" + text + "</color>";
        }

        private static string Hex(Color color)
        {
            return ColorUtility.ToHtmlStringRGBA(color);
        }

        /// <summary>The attitude indicator: sky and earth behind a window, turned by roll and
        /// moved by pitch, with a fixed aircraft symbol in the middle.</summary>
        private void BuildAttitude(Transform canvas, Vector2 position, float size)
        {
            var window = Ui.Rect(canvas, "Attitude", position, new Vector2(size, size));
            window.gameObject.AddComponent<RectMask2D>();
            _roll = Ui.Rect(window, "Roll", Vector2.zero, Vector2.zero);
            _pitch = Ui.Rect(_roll, "Pitch", Vector2.zero, Vector2.zero);
            _sky = Ui.Box(_pitch, "Sky", new Vector2(0, 600), new Vector2(1200, 1200), Palette.Sky);
            _ground = Ui.Box(_pitch, "Ground", new Vector2(0, -600), new Vector2(1200, 1200), Palette.Ground);
            Ui.Box(_pitch, "Horizon", Vector2.zero, new Vector2(1200, 2), Palette.Primary);
            for (var degrees = -30; degrees <= 30; degrees += 10)
            {
                if (degrees != 0)
                {
                    Ui.Box(_pitch, "Pitch" + degrees, new Vector2(0, degrees * MmPerDegree), new Vector2(degrees % 20 == 0 ? 60 : 34, 1.5f), Palette.Secondary);
                }
            }
            Ui.Box(window, "WingLeft", new Vector2(-38, 0), new Vector2(44, 5), Palette.Caution);
            Ui.Box(window, "WingRight", new Vector2(38, 0), new Vector2(44, 5), Palette.Caution);
            Ui.Box(window, "Center", Vector2.zero, new Vector2(7, 7), Palette.Caution);
        }
    }
}
