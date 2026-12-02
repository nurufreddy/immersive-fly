// The connection to the bridge's telemetry WebSocket (ws://<ground PC>:8765), by the same
// rules as the cockpit display (ground/cockpit_display/src/socket.ts).
//
// A WebSocket is a connection that stays open, so the bridge can push a frame the moment it
// has one. This client only listens: it never sends anything. When the connection closes
// (bridge stopped, restarted, or the Wi-Fi dropped) it opens a new one after a second,
// forever. If the connection stays open but frames stop coming for 3 seconds, it closes it
// and starts a fresh one.
//
// The connection runs on a background thread, so waiting for the network never holds up
// drawing. Unity objects may only be touched from the main thread, so the client only
// collects what happened, and the app picks that up once per frame with Poll().

using System;
using System.Collections.Generic;
using System.IO;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace ImmersiveFly.Vr.Core
{
    public sealed class TelemetryClient : IDisposable
    {
        /// <summary>At most this many events wait for Poll(): 10 s of frames. Older ones are
        /// dropped, for example while the headset is off and the app is paused.</summary>
        public const int MaxPendingEvents = 200;

        /// <summary>A telemetry frame is about 3 KB. A message above this size is not from
        /// our bridge, so the connection is closed.</summary>
        public const int MaxMessageBytes = 1 << 20;

        private readonly TimeSpan _reconnectDelay;
        private readonly TimeSpan _deadAfter;
        private readonly object _gate = new object();
        private List<Event> _incoming = new List<Event>();
        private List<Event> _draining = new List<Event>();
        private SocketStatus _status = SocketStatus.Closed;
        private SocketStatus? _reported;
        private int _generation;
        private CancellationTokenSource _stop;
        private string _lastError;

        public TelemetryClient(
            Uri uri,
            double reconnectDelayS = HudSettings.ReconnectDelayS,
            double deadAfterS = HudSettings.FeedDeadAfterS)
        {
            if (uri == null || (uri.Scheme != "ws" && uri.Scheme != "wss"))
            {
                throw new ArgumentException("The bridge address must start with ws:// or wss://.", nameof(uri));
            }
            if (!(reconnectDelayS >= 0) || !(deadAfterS > 0))
            {
                throw new ArgumentOutOfRangeException(nameof(deadAfterS), "The delays must be positive.");
            }
            Uri = uri;
            _reconnectDelay = TimeSpan.FromSeconds(reconnectDelayS);
            _deadAfter = TimeSpan.FromSeconds(deadAfterS);
        }

        public Uri Uri { get; }

        /// <summary>Why the last connection failed or closed, for the log. null when unknown.</summary>
        public string LastError
        {
            get
            {
                lock (_gate)
                {
                    return _lastError;
                }
            }
        }

        public bool Running => _stop != null;

        /// <summary>Start connecting, in the background. Call from one thread only, like Stop
        /// and Poll.</summary>
        public void Start()
        {
            if (_stop != null)
            {
                return;
            }
            int generation;
            lock (_gate)
            {
                _generation += 1;
                generation = _generation;
                _incoming.Clear();
            }
            var stop = new CancellationTokenSource();
            _stop = stop;
            Task.Run(() => RunAsync(generation, stop.Token)).ContinueWith(_ => stop.Dispose(), TaskScheduler.Default);
        }

        /// <summary>Close the connection and stop reconnecting. Returns at once; the
        /// background work ends on its own.</summary>
        public void Stop()
        {
            var stop = _stop;
            if (stop == null)
            {
                return;
            }
            _stop = null;
            lock (_gate)
            {
                _generation += 1; // anything the old connection still reports is ignored
                _status = SocketStatus.Closed;
                _incoming.Clear();
            }
            stop.Cancel();
        }

        public void Dispose()
        {
            Stop();
        }

        /// <summary>
        /// Hand over what happened since the last call, oldest first: status changes and
        /// messages. Ends with the current status if it changed, even when the events that
        /// said so were dropped.
        /// </summary>
        public void Poll(Action<SocketStatus> status, Action<string> message)
        {
            SocketStatus current;
            lock (_gate)
            {
                var swap = _draining;
                _draining = _incoming;
                _incoming = swap;
                current = _status;
            }
            try
            {
                foreach (var item in _draining)
                {
                    if (item.IsStatus)
                    {
                        _reported = item.Status;
                        status(item.Status);
                    }
                    else
                    {
                        message(item.Text);
                    }
                }
            }
            finally
            {
                _draining.Clear();
            }
            if (_reported != current)
            {
                _reported = current;
                status(current);
            }
        }

        private async Task RunAsync(int generation, CancellationToken stop)
        {
            var buffer = new byte[16 * 1024];
            var message = new MemoryStream();
            while (!stop.IsCancellationRequested)
            {
                Report(generation, SocketStatus.Connecting);
                using (var socket = new ClientWebSocket())
                {
                    var opened = false;
                    try
                    {
                        using (var connect = CancellationTokenSource.CreateLinkedTokenSource(stop))
                        {
                            // Like the display's watchdog: a connection that has not opened
                            // after 3 s is given up, and the next try starts a second later.
                            connect.CancelAfter(_deadAfter);
                            await socket.ConnectAsync(Uri, connect.Token).ConfigureAwait(false);
                        }
                        opened = true;
                        Report(generation, SocketStatus.Open);
                        await ReceiveAsync(generation, socket, buffer, message, stop).ConfigureAwait(false);
                    }
                    catch (OperationCanceledException) when (!stop.IsCancellationRequested)
                    {
                        Remember(
                            generation,
                            opened
                                ? "The bridge sent nothing for " + Format.Duration(_deadAfter.TotalSeconds) + "."
                                : "No answer from " + Uri + " within " + Format.Duration(_deadAfter.TotalSeconds) + ".");
                    }
                    catch (Exception error) when (!(error is OutOfMemoryException))
                    {
                        // Refused, dropped, not a WebSocket, or stopped: all end the same way,
                        // with a new connection a second later.
                        Remember(generation, error);
                    }
                }
                if (stop.IsCancellationRequested)
                {
                    break;
                }
                Report(generation, SocketStatus.Closed);
                try
                {
                    await Task.Delay(_reconnectDelay, stop).ConfigureAwait(false);
                }
                catch (OperationCanceledException)
                {
                    break;
                }
            }
        }

        private async Task ReceiveAsync(
            int generation,
            ClientWebSocket socket,
            byte[] buffer,
            MemoryStream message,
            CancellationToken stop)
        {
            while (true)
            {
                message.SetLength(0);
                WebSocketReceiveResult result;
                using (var quiet = CancellationTokenSource.CreateLinkedTokenSource(stop))
                {
                    // The watchdog: no complete message for 3 s closes the connection.
                    quiet.CancelAfter(_deadAfter);
                    do
                    {
                        result = await socket.ReceiveAsync(new ArraySegment<byte>(buffer), quiet.Token).ConfigureAwait(false);
                        if (result.MessageType == WebSocketMessageType.Close)
                        {
                            Remember(generation, "The bridge closed the connection.");
                            await AnswerCloseAsync(socket).ConfigureAwait(false);
                            return;
                        }
                        if (message.Length + result.Count > MaxMessageBytes)
                        {
                            throw new InvalidDataException("A message from the bridge was larger than 1 MB.");
                        }
                        message.Write(buffer, 0, result.Count);
                    }
                    while (!result.EndOfMessage);
                }
                // The bridge sends text. Anything else is ignored, like the display does.
                if (result.MessageType == WebSocketMessageType.Text)
                {
                    var text = Encoding.UTF8.GetString(message.GetBuffer(), 0, (int)message.Length);
                    Enqueue(generation, new Event(text));
                }
            }
        }

        /// <summary>The polite end of a WebSocket: answer the bridge's close. If that fails,
        /// disposing the socket ends the connection anyway.</summary>
        private static async Task AnswerCloseAsync(ClientWebSocket socket)
        {
            try
            {
                using (var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(1)))
                {
                    await socket.CloseOutputAsync(WebSocketCloseStatus.NormalClosure, string.Empty, timeout.Token)
                        .ConfigureAwait(false);
                }
            }
            catch (Exception error) when (!(error is OutOfMemoryException))
            {
                // Nothing to do: the connection is over either way.
            }
        }

        private void Report(int generation, SocketStatus status)
        {
            lock (_gate)
            {
                if (generation != _generation)
                {
                    return;
                }
                _status = status;
                AddLocked(new Event(status));
            }
        }

        private void Enqueue(int generation, Event item)
        {
            lock (_gate)
            {
                if (generation == _generation)
                {
                    AddLocked(item);
                }
            }
        }

        private void AddLocked(Event item)
        {
            if (_incoming.Count >= MaxPendingEvents)
            {
                _incoming.RemoveAt(0);
            }
            _incoming.Add(item);
        }

        private void Remember(int generation, Exception error)
        {
            Remember(generation, error.GetBaseException().Message);
        }

        private void Remember(int generation, string text)
        {
            lock (_gate)
            {
                if (generation == _generation)
                {
                    _lastError = text;
                }
            }
        }

        private readonly struct Event
        {
            public readonly bool IsStatus;
            public readonly SocketStatus Status;
            public readonly string Text;

            public Event(SocketStatus status)
            {
                IsStatus = true;
                Status = status;
                Text = null;
            }

            public Event(string text)
            {
                IsStatus = false;
                Status = default;
                Text = text;
            }
        }
    }
}
