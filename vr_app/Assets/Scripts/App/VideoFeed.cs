// The camera pictures from fly-video (ground/video) on the ground PC, asked for one after
// another and kept for VideoPanel. Core/VideoPoll.cs decides what to ask for and whether the
// video is live; this side makes the HTTP requests with Unity's UnityWebRequest.
//
// Each answer is one JPEG with its header (X-Fly-Frame). Unity's DownloadHandlerTexture
// decodes it on a worker thread, not inside one of the headset's frames (docs/video.md), and
// makes a new texture for each picture. The texture before the newest is destroyed when the
// next picture comes, so textures never pile up in memory, and the one on the panel is never
// destroyed while it is drawn.
//
// It runs in both views, so the picture is there at once when the pilot comes back from the
// local view. It stops while the app is paused (the headset is off), like the telemetry.

using System;
using System.Collections;
using ImmersiveFly.Vr.Core;
using UnityEngine;
using UnityEngine.Networking;

namespace ImmersiveFly.Vr.App
{
    [DefaultExecutionOrder(-90)]
    public sealed class VideoFeed : MonoBehaviour
    {
        [SerializeField]
        private CockpitApp app;

        private VideoPoll _poll;
        private Coroutine _loop;
        private UnityWebRequest _request;
        private Texture2D _texture;
        private Texture2D _previous;
        private string _loggedProblem;
        private bool _loggedShowing;

        /// <summary>What was asked for and what came. null before Start.</summary>
        public VideoPoll Poll => _poll;

        /// <summary>The newest picture, or null before the first.</summary>
        public Texture2D Texture => _texture;

        private void Start()
        {
            _poll = new VideoPoll(app.Settings.VideoUrl);
            Debug.Log("[Immersive Fly] Camera pictures come from " + _poll.BaseUrl + ".");
            Begin();
        }

        private void OnEnable()
        {
            // Enabled again after Start. The first time, Start begins, once the settings are read.
            if (_poll != null)
            {
                Begin();
            }
        }

        private void OnDisable()
        {
            End();
        }

        private void OnApplicationPause(bool paused)
        {
            if (paused)
            {
                End();
            }
            else if (isActiveAndEnabled && _poll != null)
            {
                Begin();
            }
        }

        private void OnDestroy()
        {
            End();
            if (_texture != null)
            {
                Destroy(_texture);
            }
            if (_previous != null)
            {
                Destroy(_previous);
            }
        }

        private void Update()
        {
            Log();
        }

        private void Begin()
        {
            if (_loop == null)
            {
                _loop = StartCoroutine(Run());
            }
        }

        private void End()
        {
            if (_loop != null)
            {
                StopCoroutine(_loop);
                _loop = null;
            }
            if (_request != null)
            {
                _request.Abort();
                _request.Dispose();
                _request = null;
            }
        }

        private IEnumerator Run()
        {
            while (true)
            {
                var parameters = DownloadedTextureParams.Default;
                // Only drawn, never read by a script: no copy of the pixels in memory.
                parameters.readable = false;
                // Shown larger than its pixels, so no smaller copies (mipmaps) are needed.
                parameters.mipmapChain = false;
                var request = UnityWebRequestTexture.GetTexture(_poll.NextUrl, parameters);
                request.timeout = VideoSettings.TimeoutS;
                _request = request;
                UnityWebRequestAsyncOperation sending = null;
                string refused = null;
                try
                {
                    sending = request.SendWebRequest();
                }
                catch (InvalidOperationException e)
                {
                    // Unity refuses plain http:// unless ProjectSetup allows it.
                    refused = e.Message;
                }
                if (sending != null)
                {
                    yield return sending;
                }
                _request = null;
                double retryS;
                try
                {
                    retryS = refused != null ? _poll.Failed("Unity refused the request: " + refused) : Handle(request);
                }
                finally
                {
                    request.Dispose();
                }
                if (retryS > 0)
                {
                    yield return new WaitForSecondsRealtime((float)retryS);
                }
            }
        }

        /// <summary>Take what came back. Returns how long to wait before asking again.</summary>
        private double Handle(UnityWebRequest request)
        {
            var code = request.responseCode;
            if (code == 204)
            {
                _poll.NoPicture();
                return 0;
            }
            if (request.result != UnityWebRequest.Result.Success || code != 200)
            {
                return _poll.Failed(Describe(request));
            }
            if (!VideoFrameReader.TryParse(request.GetResponseHeader(VideoFrameReader.HttpHeader), out var header, out var error))
            {
                return _poll.Failed("A picture came with a header the app cannot use: " + error + ".");
            }
            var texture = DownloadHandlerTexture.GetContent(request);
            if (texture == null)
            {
                return _poll.Failed("A picture could not be decoded.");
            }
            texture.name = "Camera picture " + header.Sequence;
            texture.wrapMode = TextureWrapMode.Clamp;
            if (_previous != null)
            {
                Destroy(_previous);
            }
            _previous = _texture;
            _texture = texture;
            _poll.Received(header, CockpitApp.Now);
            return 0;
        }

        private string Describe(UnityWebRequest request)
        {
            switch (request.result)
            {
                case UnityWebRequest.Result.ConnectionError:
                    return "Can't reach fly-video at " + _poll.BaseUrl + " (" + request.error + ").";
                case UnityWebRequest.Result.DataProcessingError:
                    return "A picture could not be decoded (" + request.error + ").";
                default:
                    return "fly-video answered " + request.responseCode + " (" + (request.error ?? "not a picture") + ").";
            }
        }

        private void Log()
        {
            // For adb logcat: what changed, not every picture.
            if (_poll == null)
            {
                return;
            }
            var problem = _poll.Problem;
            if (problem != null && problem != _loggedProblem)
            {
                _loggedProblem = problem;
                Debug.Log("[Immersive Fly] Camera pictures: " + problem);
            }
            var state = _poll.State(CockpitApp.Now);
            var showing = state == VideoState.Live || state == VideoState.Late;
            if (showing == _loggedShowing)
            {
                return;
            }
            _loggedShowing = showing;
            if (showing)
            {
                _loggedProblem = null;
                Debug.Log("[Immersive Fly] Camera pictures are coming from " + _poll.BaseUrl + ", source " + _poll.Latest.Source + ".");
            }
            else
            {
                Debug.Log("[Immersive Fly] Video lost: no picture for " + Format.Duration(VideoSettings.LostAfterS) + ". Showing the stand-in view.");
            }
        }
    }
}
