// The app's root: where the bridge is, the telemetry connection, and what the HUD shows.
//
// It runs before the other scripts each frame (DefaultExecutionOrder), so they all draw
// the same View. The connection itself runs in the background (TelemetryClient); here it is
// only collected, once per frame, on Unity's main thread.

using System;
using System.IO;
using ImmersiveFly.Vr.Core;
using UnityEngine;

namespace ImmersiveFly.Vr.App
{
    [DefaultExecutionOrder(-100)]
    public sealed class CockpitApp : MonoBehaviour
    {
        private TelemetryClient _client;
        private string _loggedAlert = string.Empty;
        private string _loggedError;

        /// <summary>Where the app reads settings.json. On the Quest that is
        /// /sdcard/Android/data/(app id)/files/settings.json; vr_app/README.md shows how to
        /// put it there. Tests point it somewhere else before the scene loads.</summary>
        public static string SettingsFile { get; set; }

        /// <summary>Seconds, monotonic: the clock for the HUD and the head packets.</summary>
        public static double Now => Time.realtimeSinceStartupAsDouble;

        public BridgeSettings Settings { get; private set; }

        /// <summary>Why settings.json was not used, for the HUD. null when it was used, or
        /// when there is none.</summary>
        public string SettingsProblem { get; private set; }

        public HudModel Model { get; private set; }

        /// <summary>What the HUD shows this frame.</summary>
        public HudView View { get; private set; }

        private void Awake()
        {
            Settings = LoadSettings(out var problem);
            SettingsProblem = problem;
            if (problem != null)
            {
                Debug.LogWarning("[Immersive Fly] " + problem);
            }
            Debug.Log("[Immersive Fly] The bridge is at " + Settings.TelemetryUrl + ", head packets go to port " + Settings.HeadPort + ".");
            Model = new HudModel(Settings.TelemetryUrl, Now);
            _client = new TelemetryClient(Settings.TelemetryUri);
            View = Model.View(Now);
        }

        private void OnEnable()
        {
            _client.Start();
        }

        private void OnDisable()
        {
            _client.Stop();
        }

        private void OnApplicationPause(bool paused)
        {
            // The Quest pauses the app when the headset comes off. Stop listening until it
            // is back; the HUD then shows how old the last frame is.
            if (paused)
            {
                _client.Stop();
            }
            else if (isActiveAndEnabled)
            {
                _client.Start();
            }
        }

        private void Update()
        {
            var now = Now;
            _client.Poll(status => Model.SetStatus(status, now), text => Model.Receive(text, now));
            Model.Tick(now);
            View = Model.View(now);
            Log();
        }

        private void Log()
        {
            // For adb logcat: what changed, not every frame.
            var title = View.Alert?.Title;
            if (title != _loggedAlert)
            {
                _loggedAlert = title;
                Debug.Log("[Immersive Fly] " + (title == null ? "Telemetry is live." : title + ": " + View.Alert.Detail.Replace('\n', ' ')));
            }
            var error = _client.LastError;
            if (error != null && error != _loggedError)
            {
                _loggedError = error;
                Debug.Log("[Immersive Fly] Telemetry connection: " + error);
            }
        }

        private static BridgeSettings LoadSettings(out string problem)
        {
            problem = null;
            var path = SettingsFile ?? Path.Combine(Application.persistentDataPath, BridgeSettings.FileName);
            if (!File.Exists(path))
            {
                return BridgeSettings.Default;
            }
            try
            {
                if (BridgeSettings.TryParse(File.ReadAllText(path), out var settings, out var error))
                {
                    return settings;
                }
                problem = "settings.json: " + error + ". Using " + BridgeSettings.DefaultHost + ".";
            }
            catch (Exception e) when (e is IOException || e is UnauthorizedAccessException)
            {
                problem = "settings.json could not be read (" + e.Message + "). Using " + BridgeSettings.DefaultHost + ".";
            }
            return BridgeSettings.Default;
        }
    }
}
