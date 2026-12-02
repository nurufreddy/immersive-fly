// Head packets at a steady 50 per second, from the headset's orientation each frame (M8).
//
// The same packets and rate as fly-look (ground/controls): "active" with the angles while
// the headset tracks the head, "lost" while it doesn't (taken off, tracking lost, a system
// menu open), and "stopped" three times when the app closes, as UDP can drop one. The
// bridge points the camera gimbal where the pilot looks, in SITL only, and centers it on
// lost, on stopped, or after 0.5 s of silence. Head angles never control flight.
//
// The headset draws 72 or more frames per second, so Next() is asked every frame and only
// answers with a packet when one is due.

namespace ImmersiveFly.Vr.Core
{
    /// <summary>What the headset says about the head this frame.</summary>
    public readonly struct HeadReading
    {
        public readonly bool Tracked;
        public readonly Orientation Head;

        /// <summary>Why the head is not tracked, for the bridge's log and the HUD.</summary>
        public readonly string Reason;

        private HeadReading(bool tracked, Orientation head, string reason)
        {
            Tracked = tracked;
            Head = head;
            Reason = reason;
        }

        public static HeadReading Tracking(Orientation head)
        {
            return new HeadReading(true, head, null);
        }

        public static HeadReading NotTracked(string reason)
        {
            return new HeadReading(false, Orientation.Identity, reason);
        }
    }

    public sealed class HeadStream
    {
        public const double RateHz = 50;

        /// <summary>Stopped packets sent on the way out, like fly-look.</summary>
        public const int StopPackets = 3;

        private const double Period = 1 / RateHz;

        private readonly HeadPacketWriter _writer;
        private double? _dueS;

        public HeadStream(HeadTracker tracker = null, HeadPacketWriter writer = null)
        {
            Tracker = tracker ?? new HeadTracker();
            _writer = writer ?? new HeadPacketWriter();
        }

        public HeadTracker Tracker { get; }

        public string Session => _writer.Session;

        /// <summary>What the last packet said: "active", "lost" or "stopped". null before
        /// the first packet.</summary>
        public string State { get; private set; }

        /// <summary>The angles of the last active packet.</summary>
        public HeadAngles Angles { get; private set; }

        /// <summary>Why the head was lost, with the last lost or stopped packet.</summary>
        public string Detail { get; private set; }

        /// <summary>The packet to send now, or null when the next one is not due yet.</summary>
        public string Next(double nowS, HeadReading reading)
        {
            if (_dueS != null && nowS < _dueS.Value)
            {
                return null;
            }
            // Keep the average at 50 per second when frames come at other rates. After a slow
            // frame, start again from now instead of sending a burst to catch up.
            _dueS = _dueS == null ? nowS + Period : _dueS.Value + Period;
            if (_dueS.Value <= nowS)
            {
                _dueS = nowS + Period;
            }
            if (reading.Tracked && Tracker.TryAngles(reading.Head, out var angles))
            {
                State = "active";
                Angles = angles;
                Detail = null;
                return _writer.Active(angles);
            }
            var reason = reading.Tracked ? "The headset's orientation is not usable." : reading.Reason;
            State = "lost";
            Detail = reason;
            return _writer.Lost(reason);
        }

        /// <summary>The packets to send when the app closes.</summary>
        public string[] Stop(string detail)
        {
            var packets = new string[StopPackets];
            for (var i = 0; i < StopPackets; i++)
            {
                packets[i] = _writer.Stopped(detail);
            }
            State = "stopped";
            Detail = detail;
            _dueS = null;
            return packets;
        }

        /// <summary>The packets to send when the app pauses, for example when the headset
        /// comes off: lost, three times, so the bridge centers the camera now instead of
        /// after 0.5 s of silence. When the app comes back, Next() sends at once.</summary>
        public string[] Pause(string detail)
        {
            var packets = new string[StopPackets];
            for (var i = 0; i < StopPackets; i++)
            {
                packets[i] = _writer.Lost(detail);
            }
            State = "lost";
            Detail = detail;
            _dueS = null;
            return packets;
        }
    }
}
