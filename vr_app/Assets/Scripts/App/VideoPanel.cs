// The remote view: the camera picture on a large panel, placed where the camera points.
//
// When the gimbal turns right, the panel moves right with it, so whatever the pilot sees in
// the picture is in the direction it really is from the drone. While the gimbal catches up
// with the head, the panel shows where the camera points now, not where the head points:
// that is honest about the delay, and easier on the stomach than a picture stuck to the head.
// Without a gimbal the panel stays straight ahead.
//
// The big alerts (BRIDGE OFFLINE, LINK LOST, NO DATA) show on the picture, where the pilot
// is looking.

using ImmersiveFly.Vr.Core;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace ImmersiveFly.Vr.App
{
    [DefaultExecutionOrder(20)]
    public sealed class VideoPanel : MonoBehaviour
    {
        /// <summary>From the pilot's eyes to the panel.</summary>
        public const float DistanceM = 1.6f;

        /// <summary>16 by 9, like the camera picture.</summary>
        public static readonly Vector2 SizeMm = new Vector2(2000, 1125);

        [SerializeField]
        private CockpitApp app;

        [SerializeField]
        private StandInWorld standIn;

        private RawImage _picture;
        private TextMeshProUGUI _label;
        private GameObject _alertBox;
        private TextMeshProUGUI _alertTitle;
        private TextMeshProUGUI _alertDetail;

        /// <summary>How wide the panel looks from the pilot's eyes, in degrees (64).</summary>
        public static float HorizontalFovDegrees => 2f * Mathf.Atan(SizeMm.x * Ui.Millimeter / 2f / DistanceM) * Mathf.Rad2Deg;

        private void Awake()
        {
            var canvas = Ui.Canvas(transform, "Video", SizeMm);
            _picture = Ui.Rect(canvas, "Picture", Vector2.zero, SizeMm).gameObject.AddComponent<RawImage>();
            _picture.raycastTarget = false;
            _label = Ui.Text(canvas, "Label", new Vector2(-SizeMm.x / 2 + 420, SizeMm.y / 2 - 40), new Vector2(800, 40), 26, TextAlignmentOptions.MidlineLeft, FontStyles.Bold);
            var box = Ui.Box(canvas, "Alert", Vector2.zero, new Vector2(1300, 300), new Color(0.02f, 0.03f, 0.05f, 0.88f));
            _alertBox = box.gameObject;
            _alertTitle = Ui.Text(box.rectTransform, "Title", new Vector2(0, 60), new Vector2(1240, 110), 96, TextAlignmentOptions.Center, FontStyles.Bold);
            _alertDetail = Ui.Text(box.rectTransform, "Detail", new Vector2(0, -60), new Vector2(1240, 130), 40, TextAlignmentOptions.Center);
            _alertDetail.textWrappingMode = TextWrappingModes.Normal;
            _alertBox.SetActive(false);
        }

        private void Start()
        {
            _picture.texture = standIn != null ? standIn.Texture : null;
        }

        private void Update()
        {
            var view = app.View;
            var camera = view.Camera;
            var yaw = camera != null ? (float)Format.Degrees(camera.Yaw) : 0f;
            var pitch = camera != null ? (float)Format.Degrees(camera.Pitch) : 0f;
            // Unity turns x first (a positive x tilts down), then y (a positive y turns right).
            var direction = Quaternion.Euler(-pitch, yaw, 0f);
            transform.localRotation = direction;
            transform.localPosition = direction * new Vector3(0f, 0f, DistanceM);

            var where = camera == null
                ? "no gimbal, looking out of the nose"
                : "camera " + Format.CameraText(camera.Yaw, camera.Pitch);
            Ui.Show(_label, "STAND-IN VIEW  ·  " + where, camera == null || camera.Live ? Palette.Info : Palette.Stale);

            var alert = view.Alert;
            if (alert == null)
            {
                if (_alertBox.activeSelf)
                {
                    _alertBox.SetActive(false);
                }
                return;
            }
            if (!_alertBox.activeSelf)
            {
                _alertBox.SetActive(true);
            }
            Ui.Show(_alertTitle, alert.Title, alert.Level == AlertLevel.Warning ? Palette.Warning : Palette.Info);
            Ui.Show(_alertDetail, alert.Detail, Palette.Primary);
        }
    }
}
