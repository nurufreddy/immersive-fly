// The remote view: the camera picture on a large panel, placed where the camera pointed when
// the picture was taken (display anchoring, docs/video.md).
//
// The pictures come from fly-video (VideoFeed), and each one says where the camera pointed.
// The panel goes there, as seen from the cockpit, which turns with the plane, and is as wide
// as the camera sees. So whatever the pilot sees in the picture is in the direction it really
// is from the drone, at its real size. Turning the head never drags the picture along, and
// the video's delay shows only as the panel catching up when the camera turns.
//
// Without pictures (fly-video not running, or none for 1.5 s) the panel shows the stand-in
// (StandInWorld), placed the same way, and its label says so. Core/VideoPanelModel.cs makes
// these decisions; this script only draws them.
//
// The label sits just above the picture, outside it (VideoPanelLayout.LabelBox): the
// picture can carry text of its own, like fly-video's caption at its top left.
//
// The big alerts (BRIDGE OFFLINE, LINK LOST, NO DATA) show on the picture, where the pilot
// is looking.

using System;
using ImmersiveFly.Vr.Core;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace ImmersiveFly.Vr.App
{
    [DefaultExecutionOrder(20)]
    public sealed class VideoPanel : MonoBehaviour
    {
        // The label's letters, in its 40 mm box: 26 mm, 0.9 degrees tall at 1.6 m.
        private const float LabelTextMm = 26f;

        [SerializeField]
        private CockpitApp app;

        [SerializeField]
        private StandInWorld standIn;

        [SerializeField]
        private VideoFeed feed;

        private RectTransform _canvas;
        private RectTransform _pictureRect;
        private RawImage _picture;
        private TextMeshProUGUI _label;
        private GameObject _alertBox;
        private TextMeshProUGUI _alertTitle;
        private TextMeshProUGUI _alertDetail;
        private Vector2 _sizeMm;

        /// <summary>The stand-in panel's size: 2 m by 1.125 m, 16 by 9.</summary>
        public static Vector2 StandInSizeMm =>
            new Vector2((float)(VideoPanelLayout.StandInWidthM / Ui.Millimeter), (float)(VideoPanelLayout.StandInHeightM / Ui.Millimeter));

        /// <summary>How wide the stand-in panel looks from the pilot's eyes, in degrees (64).</summary>
        public static float HorizontalFovDegrees => (float)(VideoPanelLayout.StandInFovRad * 180 / Math.PI);

        /// <summary>What the panel shows this frame. null before the first frame.</summary>
        public VideoPanelView Shown { get; private set; }

        /// <summary>The panel's size now, in millimeters.</summary>
        public Vector2 SizeMm => _sizeMm;

        private void Awake()
        {
            _sizeMm = StandInSizeMm;
            _canvas = Ui.Canvas(transform, "Video", _sizeMm);
            _pictureRect = Ui.Rect(_canvas, "Picture", Vector2.zero, _sizeMm);
            _picture = _pictureRect.gameObject.AddComponent<RawImage>();
            _picture.raycastTarget = false;
            _label = Ui.Text(_canvas, "Label", Vector2.zero, Vector2.zero, LabelTextMm, TextAlignmentOptions.MidlineLeft, FontStyles.Bold);
            PlaceLabel(_sizeMm);
            var box = Ui.Box(_canvas, "Alert", Vector2.zero, new Vector2(1300, 300), new Color(0.02f, 0.03f, 0.05f, 0.88f));
            _alertBox = box.gameObject;
            _alertTitle = Ui.Text(box.rectTransform, "Title", new Vector2(0, 60), new Vector2(1240, 110), 96, TextAlignmentOptions.Center, FontStyles.Bold);
            _alertDetail = Ui.Text(box.rectTransform, "Detail", new Vector2(0, -60), new Vector2(1240, 130), 40, TextAlignmentOptions.Center);
            _alertDetail.textWrappingMode = TextWrappingModes.Normal;
            _alertBox.SetActive(false);
        }

        // LateUpdate: after VideoFeed has taken this frame's picture (coroutines run between
        // Update and LateUpdate), so a new picture shows in the frame it came.
        private void LateUpdate()
        {
            var view = app.View;
            var poll = feed != null ? feed.Poll : null;
            var texture = feed != null ? feed.Texture : null;
            var panel = VideoPanelModel.Decide(poll, view, CockpitApp.Now, texture != null ? texture.width : 0, texture != null ? texture.height : 0);
            Shown = panel;

            Texture picture = panel.ShowVideo ? texture : (standIn != null ? standIn.Texture : null);
            if (_picture.texture != picture)
            {
                _picture.texture = picture;
            }
            if (standIn != null)
            {
                // The stand-in camera draws only while its picture is on the panel.
                standIn.SetWanted(!panel.ShowVideo);
            }

            panel.Aim.UnityEuler(out var x, out var y, out var z);
            var direction = Quaternion.Euler((float)x, (float)y, (float)z);
            transform.localRotation = direction;
            transform.localPosition = direction * new Vector3(0f, 0f, (float)VideoPanelLayout.DistanceM);
            Resize(new Vector2((float)(panel.WidthM / Ui.Millimeter), (float)(panel.HeightM / Ui.Millimeter)));
            Ui.Show(_label, panel.Label, ColorOf(panel.Tone));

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

        /// <summary>A camera that sees wider or narrower than the stand-in gets a bigger or
        /// smaller panel. Only changed when it changes, so the canvas is not rebuilt every frame.</summary>
        private void Resize(Vector2 sizeMm)
        {
            if (sizeMm == _sizeMm)
            {
                return;
            }
            _sizeMm = sizeMm;
            _canvas.sizeDelta = sizeMm;
            _pictureRect.sizeDelta = sizeMm;
            PlaceLabel(sizeMm);
        }

        /// <summary>Just above the picture, starting at its left edge, as wide as the picture
        /// (VideoPanelLayout.LabelBox).</summary>
        private void PlaceLabel(Vector2 sizeMm)
        {
            VideoPanelLayout.LabelBox(sizeMm.x * Ui.Millimeter, sizeMm.y * Ui.Millimeter, out var x, out var y, out var width, out var height);
            _label.rectTransform.anchoredPosition = new Vector2((float)(x / Ui.Millimeter), (float)(y / Ui.Millimeter));
            _label.rectTransform.sizeDelta = new Vector2((float)(width / Ui.Millimeter), (float)(height / Ui.Millimeter));
        }

        private static Color ColorOf(VideoTone tone)
        {
            switch (tone)
            {
                case VideoTone.Warning:
                    return Palette.Warning;
                case VideoTone.Stale:
                    return Palette.Stale;
                default:
                    return Palette.Info;
            }
        }
    }
}
