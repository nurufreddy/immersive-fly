// Body tracking, shown only (M8): a small figure in front of the pilot, off to the right,
// that moves like a mirror image. Meta's OVRBody reads the upper body from the headset and
// OVRSkeleton places the joints; this script only says whether it works. The body controls
// nothing.

using TMPro;
using UnityEngine;

namespace ImmersiveFly.Vr.App
{
    public sealed class BodyMirror : MonoBehaviour
    {
        [SerializeField]
        private OVRSkeleton body;

        private TextMeshProUGUI _label;

        private void Awake()
        {
            // The label stays readable: its canvas is not mirrored or shrunk with the figure.
            var canvas = Ui.Canvas(transform.parent != null ? transform.parent : transform, "BodyLabel", new Vector2(420, 50));
            canvas.position = transform.position + Vector3.up * 0.32f;
            canvas.rotation = Quaternion.LookRotation(canvas.position - Vector3.zero, Vector3.up);
            _label = Ui.Text(canvas, "Text", Vector2.zero, new Vector2(420, 50), 22, TextAlignmentOptions.Center, FontStyles.Bold);
        }

        private void Update()
        {
            var tracking = body != null && body.IsDataValid;
            Ui.Show(_label, tracking ? "BODY  ·  tracking" : "BODY  ·  no data", tracking ? Palette.Secondary : Palette.Stale);
        }
    }
}
