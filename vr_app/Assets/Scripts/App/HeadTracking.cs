// Where the pilot looks, sent to the bridge 50 times per second (M8). The bridge turns the
// camera gimbal there, in SITL only. Head angles never control flight.
//
// The headset's orientation comes from OVRCameraRig's CenterEyeAnchor. The first good
// orientation becomes straight ahead, and so does the pilot's way of facing after a system
// recenter (hold the Meta button). In the editor without a headset, DesktopLook turns the
// camera and that stands in for the head.

using System;
using System.Net.Sockets;
using ImmersiveFly.Vr.Core;
using UnityEngine;
using UnityEngine.XR;

namespace ImmersiveFly.Vr.App
{
    public sealed class HeadTracking : MonoBehaviour
    {
        [Tooltip("The headset: OVRCameraRig's CenterEyeAnchor.")]
        [SerializeField]
        private Transform head;

        [SerializeField]
        private CockpitApp app;

        private HeadStream _stream;
        private UdpPacketSender _sender;
        private bool _centered;
        private bool _stopped;
        private bool _listening;

        /// <summary>Why head packets cannot be sent, for the HUD. null while they can.</summary>
        public string Problem { get; private set; }

        /// <summary>What the last packet said, for the HUD: "active", "lost" or "stopped".</summary>
        public string State => _stream?.State;

        public HeadStream Stream => _stream;

        /// <summary>Head packets sent so far.</summary>
        public long PacketsSent => _sender?.Sent ?? 0;

        private void Start()
        {
            _stream = new HeadStream();
            try
            {
                _sender = new UdpPacketSender(app.Settings.Host, app.Settings.HeadPort);
            }
            catch (Exception e) when (e is ArgumentException || e is SocketException)
            {
                Problem = "Head packets cannot be sent: " + e.Message;
                Debug.LogWarning("[Immersive Fly] " + Problem);
            }
            if (OVRManager.display != null)
            {
                OVRManager.display.RecenteredPose += Recenter;
                _listening = true;
            }
        }

        private void Update()
        {
            if (_stream == null || _sender == null || _stopped)
            {
                return;
            }
            var reading = Read();
            if (reading.Tracked && !_centered)
            {
                _centered = _stream.Tracker.Recenter(reading.Head);
            }
            var packet = _stream.Next(CockpitApp.Now, reading);
            if (packet != null)
            {
                Problem = _sender.Send(packet) ? null : "Head packets are not getting out: " + _sender.LastError;
            }
        }

        /// <summary>The way the pilot faces now becomes straight ahead.</summary>
        public void Recenter()
        {
            if (_stream == null)
            {
                return;
            }
            var reading = Read();
            if (reading.Tracked)
            {
                _centered = _stream.Tracker.Recenter(reading.Head);
            }
        }

        private HeadReading Read()
        {
            if (head == null)
            {
                return HeadReading.NotTracked("The app has no headset to read.");
            }
            if (XRSettings.isDeviceActive)
            {
                if (!OVRManager.isHmdPresent)
                {
                    return HeadReading.NotTracked("The headset is not connected.");
                }
                var manager = OVRManager.instance;
                if (manager != null && !manager.isUserPresent)
                {
                    return HeadReading.NotTracked("The headset was taken off.");
                }
                if (!OVRManager.hasInputFocus)
                {
                    return HeadReading.NotTracked("A system menu is open.");
                }
                if (!OVRPlugin.GetNodeOrientationTracked(OVRPlugin.Node.Head))
                {
                    return HeadReading.NotTracked("The headset lost tracking.");
                }
            }
            var q = head.rotation;
            return HeadReading.Tracking(new Orientation(q.x, q.y, q.z, q.w));
        }

        private void OnApplicationPause(bool paused)
        {
            if (!paused || _stream == null || _sender == null || _stopped)
            {
                return;
            }
            foreach (var packet in _stream.Pause("The VR app is paused."))
            {
                _sender.Send(packet);
            }
        }

        private void OnApplicationQuit()
        {
            Stop("The VR app closed.");
        }

        private void OnDestroy()
        {
            if (_listening && OVRManager.display != null)
            {
                OVRManager.display.RecenteredPose -= Recenter;
            }
            Stop("The VR app closed.");
        }

        private void Stop(string detail)
        {
            if (_stopped || _stream == null || _sender == null)
            {
                return;
            }
            _stopped = true;
            foreach (var packet in _stream.Stop(detail))
            {
                _sender.Send(packet);
            }
            _sender.Dispose();
        }
    }
}
