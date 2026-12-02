// Builds the Quest 3 app (an Android APK) from the command line, for vr_app/README.md:
//   Unity -batchmode -projectPath vr_app -buildTarget Android
//         -executeMethod ImmersiveFly.Vr.Editor.BuildApk.Build -quit
// The APK goes to vr_app/Builds/ImmersiveFly.apk (ignored by git). A failed build exits
// with code 1.

using System.IO;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEngine;

namespace ImmersiveFly.Vr.Editor
{
    public static class BuildApk
    {
        public const string OutputPath = "Builds/ImmersiveFly.apk";

        [MenuItem("Immersive Fly/Build APK", priority = 3)]
        public static void Build()
        {
            Directory.CreateDirectory(Path.GetDirectoryName(OutputPath));
            var options = new BuildPlayerOptions
            {
                scenes = new[] { CockpitSceneBuilder.ScenePath },
                locationPathName = OutputPath,
                target = BuildTarget.Android,
                targetGroup = BuildTargetGroup.Android,
                options = BuildOptions.None,
            };
            var report = BuildPipeline.BuildPlayer(options);
            var summary = report.summary;
            if (summary.result != BuildResult.Succeeded)
            {
                Debug.LogError("[Immersive Fly] The APK build " + summary.result + " with " + summary.totalErrors + " errors.");
                if (Application.isBatchMode)
                {
                    EditorApplication.Exit(1);
                }
                return;
            }
            var megabytes = new FileInfo(OutputPath).Length / (1024 * 1024);
            Debug.Log("[Immersive Fly] Built " + OutputPath + " (" + megabytes + " MB) in " + summary.totalTime.TotalMinutes.ToString("F0") + " min.");
        }
    }
}
