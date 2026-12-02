// Two views:
//   remote  the camera picture, for flying (the start view)
//   local   the real cockpit through the headset's cameras, called passthrough, to find the
//           sticks or talk to the safety pilot
// The instruments stay in both. Switch with the view button on the instruments (touch it
// with a fingertip), the A or X button on a Touch controller, or V on the keyboard.
//
// The headset's camera always clears to transparent. Passthrough shows through it in the
// local view; in the remote view passthrough is hidden and the headset shows black there.

using UnityEngine;

namespace ImmersiveFly.Vr.App
{
    public sealed class ViewSwitch : MonoBehaviour
    {
        public enum View
        {
            Remote,
            Local,
        }

        // A fingertip presses the button within 2 cm of its face, and must move 4 cm away
        // (or off the button) before it can press again, so one touch is one switch.
        private const float PressMm = 20f;
        private const float ReleaseMm = 40f;

        [SerializeField]
        private OVRPassthroughLayer passthrough;

        [SerializeField]
        private GameObject videoPanel;

        [SerializeField]
        private StandInWorld standIn;

        [SerializeField]
        private InstrumentPanel instruments;

        [SerializeField]
        private OVRSkeleton leftHand;

        [SerializeField]
        private OVRSkeleton rightHand;

        private bool _touching;

        public View Current { get; private set; } = View.Remote;

        private void Start()
        {
            Show(View.Remote);
        }

        private void Update()
        {
            if (Pressed())
            {
                Show(Current == View.Remote ? View.Local : View.Remote);
            }
        }

        public void Show(View view)
        {
            Current = view;
            var local = view == View.Local;
            if (passthrough != null)
            {
                passthrough.hidden = !local;
            }
            if (videoPanel != null)
            {
                videoPanel.SetActive(!local);
            }
            if (standIn != null)
            {
                standIn.SetVisible(!local);
            }
            if (instruments != null)
            {
                instruments.ShowViewButton(local ? "REMOTE VIEW" : "LOCAL VIEW");
            }
            Debug.Log("[Immersive Fly] " + (local ? "Local view: the cockpit through passthrough." : "Remote view: the camera picture."));
        }

        private bool Pressed()
        {
            if (Input.GetKeyDown(KeyCode.V))
            {
                return true;
            }
            if (OVRInput.GetDown(OVRInput.RawButton.A) || OVRInput.GetDown(OVRInput.RawButton.X))
            {
                return true;
            }
            var touching = _touching
                ? Near(leftHand, ReleaseMm) || Near(rightHand, ReleaseMm)
                : Near(leftHand, PressMm) || Near(rightHand, PressMm);
            var pressed = touching && !_touching;
            _touching = touching;
            return pressed;
        }

        /// <summary>Whether the hand's index fingertip is on the view button, within
        /// distanceMm of its face.</summary>
        private bool Near(OVRSkeleton hand, float distanceMm)
        {
            if (hand == null || instruments == null || instruments.ViewButton == null)
            {
                return false;
            }
            if (!hand.IsDataValid || !hand.IsDataHighConfidence || hand.Bones == null)
            {
                return false;
            }
            var button = instruments.ViewButton;
            foreach (var bone in hand.Bones)
            {
                if (bone.Id != OVRSkeleton.BoneId.XRHand_IndexTip && bone.Id != OVRSkeleton.BoneId.Hand_IndexTip)
                {
                    continue;
                }
                if (bone.Transform == null)
                {
                    return false;
                }
                // The button's canvas is in millimeters, so this point is in millimeters too.
                var local = button.InverseTransformPoint(bone.Transform.position);
                var margin = distanceMm - PressMm;
                var rect = button.rect;
                return local.x >= rect.xMin - margin && local.x <= rect.xMax + margin
                    && local.y >= rect.yMin - margin && local.y <= rect.yMax + margin
                    && Mathf.Abs(local.z) <= distanceMm;
            }
            return false;
        }
    }
}
