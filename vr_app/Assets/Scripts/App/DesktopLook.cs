// Look around without a headset, in the Unity editor on the ground PC: the arrow keys or
// WASD turn the view, holding the right mouse button and moving the mouse does too, and C
// centers it, like fly-look. The head packets follow, so the whole loop (head, bridge,
// gimbal, stand-in view) can be tried on a laptop. Does nothing while a headset is active.

using UnityEngine;
using UnityEngine.XR;

namespace ImmersiveFly.Vr.App
{
    public sealed class DesktopLook : MonoBehaviour
    {
        [Tooltip("What turns: the OVRCameraRig.")]
        [SerializeField]
        private Transform rig;

        [SerializeField]
        private float keyDegreesPerSecond = 60f;

        [SerializeField]
        private float mouseDegreesPerStep = 2f;

        private float _yaw;
        private float _pitch;

        private void Update()
        {
            if (rig == null || XRSettings.isDeviceActive)
            {
                return;
            }
            var step = keyDegreesPerSecond * Time.unscaledDeltaTime;
            if (Input.GetKey(KeyCode.LeftArrow) || Input.GetKey(KeyCode.A))
            {
                _yaw -= step;
            }
            if (Input.GetKey(KeyCode.RightArrow) || Input.GetKey(KeyCode.D))
            {
                _yaw += step;
            }
            if (Input.GetKey(KeyCode.UpArrow) || Input.GetKey(KeyCode.W))
            {
                _pitch += step;
            }
            if (Input.GetKey(KeyCode.DownArrow) || Input.GetKey(KeyCode.S))
            {
                _pitch -= step;
            }
            if (Input.GetMouseButton(1))
            {
                _yaw += Input.GetAxis("Mouse X") * mouseDegreesPerStep;
                _pitch += Input.GetAxis("Mouse Y") * mouseDegreesPerStep;
            }
            if (Input.GetKeyDown(KeyCode.C))
            {
                _yaw = 0;
                _pitch = 0;
            }
            _yaw = Mathf.Repeat(_yaw + 180f, 360f) - 180f;
            _pitch = Mathf.Clamp(_pitch, -89f, 89f);
            // Unity turns x first (a positive x looks down), then y (a positive y turns right).
            rig.localRotation = Quaternion.Euler(-_pitch, _yaw, 0f);
        }
    }
}
