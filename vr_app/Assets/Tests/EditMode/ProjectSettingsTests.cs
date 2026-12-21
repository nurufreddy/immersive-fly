// The settings the Quest 3 app needs, checked so a change in the editor cannot quietly undo
// them. ProjectSetup.cs is where they are set and why.

using System.IO;
using System.Linq;
using ImmersiveFly.Vr.App;
using ImmersiveFly.Vr.Editor;
using Meta.XR;
using NUnit.Framework;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.XR.Management;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.XR.Management;
using UnityEngine.XR.OpenXR;
using UnityEngine.XR.OpenXR.Features;
using UnityEngine.XR.OpenXR.Features.Interactions;
using UnityEngine.XR.OpenXR.Features.MetaQuestSupport;

namespace ImmersiveFly.Vr.EditModeTests
{
    public class ProjectSettingsTests
    {
        [Test]
        public void TheAndroidBuildIsForTheQuest()
        {
            Assert.That(PlayerSettings.GetApplicationIdentifier(NamedBuildTarget.Android), Is.EqualTo(ProjectSetup.ApplicationId));
            Assert.That(PlayerSettings.bundleVersion, Is.EqualTo(ProjectSetup.Version));
            Assert.That(PlayerSettings.Android.bundleVersionCode, Is.EqualTo(ProjectSetup.VersionCode));
            Assert.That(PlayerSettings.GetScriptingBackend(NamedBuildTarget.Android), Is.EqualTo(ScriptingImplementation.IL2CPP));
            Assert.That(PlayerSettings.Android.targetArchitectures, Is.EqualTo(AndroidArchitecture.ARM64));
            Assert.That((int)PlayerSettings.Android.minSdkVersion, Is.GreaterThanOrEqualTo(32));
            Assert.That(PlayerSettings.Android.applicationEntry, Is.EqualTo(AndroidApplicationEntry.GameActivity));
            Assert.That(PlayerSettings.GetGraphicsAPIs(BuildTarget.Android), Is.EqualTo(new[] { GraphicsDeviceType.Vulkan }));
            Assert.That(PlayerSettings.colorSpace, Is.EqualTo(ColorSpace.Linear));
            Assert.That(PlayerSettings.stereoRenderingPath, Is.EqualTo(StereoRenderingPath.Instancing));
        }

        [Test]
        public void TheAppMayUseTheNetwork()
        {
            // The bridge is on the network. Without this permission every socket fails.
            Assert.That(PlayerSettings.Android.forceInternetPermission, Is.True);
            var quest = OpenXRSettings.GetSettingsForBuildTargetGroup(BuildTargetGroup.Android).GetFeature<MetaQuestFeature>();
            var remove = new SerializedObject(quest).FindProperty("forceRemoveInternetPermission");
            Assert.That(remove, Is.Not.Null, "Unity's Meta Quest feature renamed its Internet setting");
            Assert.That(remove.boolValue, Is.False, "Unity's Meta Quest feature must not remove the Internet permission");
        }

        [Test]
        public void TheAppMayFetchPlainHttpFromFlyVideo()
        {
            // fly-video's pictures are http:// on the local network. Without this,
            // UnityWebRequest refuses them and the panel only ever shows the stand-in.
            Assert.That(PlayerSettings.insecureHttpOption, Is.EqualTo(InsecureHttpOption.AlwaysAllowed));
        }

        [Test]
        public void BothInputSystemsAreOn()
        {
            // DesktopLook and ViewSwitch use the classic Input class; OpenXR uses the Input System package.
            var player = new SerializedObject(AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/ProjectSettings.asset")[0]);
            Assert.That(player.FindProperty("activeInputHandler").intValue, Is.EqualTo(2));
        }

        [TestCase(BuildTargetGroup.Android)]
        [TestCase(BuildTargetGroup.Standalone)]
        public void OpenXrRunsTheHeadsetWithMetasFeature(BuildTargetGroup group)
        {
            var general = XRGeneralSettingsPerBuildTarget.XRGeneralSettingsForBuildTarget(group);
            Assert.That(general, Is.Not.Null);
            Assert.That(general.InitManagerOnStart, Is.True);
            Assert.That(general.Manager.activeLoaders.Any(loader => loader is OpenXRLoader), Is.True);
            var openXr = OpenXRSettings.GetSettingsForBuildTargetGroup(group);
            Assert.That(openXr.GetFeature<MetaXRFeature>().enabled, Is.True);
            Assert.That(openXr.GetFeature<OculusTouchControllerProfile>().enabled, Is.True);
            Assert.That(openXr.GetFeature<OculusTouchControllerProximityProfile>().enabled, Is.True);
            if (group == BuildTargetGroup.Android)
            {
                Assert.That(openXr.GetFeature<MetaQuestFeature>().enabled, Is.True);
            }
        }

        [Test]
        public void MetasOptionalFixesStayOff()
        {
            // Meta's Project Setup Tool offers these as optional fixes. They change how the app
            // renders or builds, untested, so ProjectSetup keeps them off. If this fails, run
            // Immersive Fly > Configure Project.
            Assert.That(PlayerSettings.gpuSkinning, Is.False, "GPU skinning");
            foreach (var group in new[] { BuildTargetGroup.Android, BuildTargetGroup.Standalone })
            {
                var openXr = OpenXRSettings.GetSettingsForBuildTargetGroup(group);
                Assert.That(On(openXr.GetFeature<SpaceWarpFeature>()), Is.False, group + ": SpaceWarp");
                Assert.That(On(openXr.GetFeature<MetaXRSpaceWarp>()), Is.False, group + ": Meta XR SpaceWarp");
                Assert.That(On(openXr.GetFeature<MetaXREyeTrackedFoveationFeature>()), Is.False, group + ": eye tracked foveation");
            }
            // SpaceWarp exists on Android, so the check above really looked at it there.
            Assert.That(OpenXRSettings.GetSettingsForBuildTargetGroup(BuildTargetGroup.Android).GetFeature<SpaceWarpFeature>(), Is.Not.Null);
            Assert.That(
                File.Exists("Assets/Plugins/Android/AndroidManifest.xml"),
                Is.False,
                "a saved Android manifest: Meta's SDK writes it when it builds");
        }

        /// <summary>A feature a platform does not have is off.</summary>
        private static bool On(OpenXRFeature feature)
        {
            return feature != null && feature.enabled;
        }

        [Test]
        public void MetasProjectConfigHasHandsBodyAndPassthrough()
        {
            var config = OVRProjectConfig.CachedProjectConfig;
            Assert.That(config.handTrackingSupport, Is.EqualTo(OVRProjectConfig.HandTrackingSupport.ControllersAndHands));
            Assert.That(config.bodyTrackingSupport, Is.EqualTo(OVRProjectConfig.FeatureSupport.Supported));
            Assert.That(config.insightPassthroughSupport, Is.EqualTo(OVRProjectConfig.FeatureSupport.Supported));
        }

        [Test]
        public void TheRenderPipelineIsUrpTunedForTheQuest()
        {
            var pipeline = GraphicsSettings.defaultRenderPipeline as UniversalRenderPipelineAsset;
            Assert.That(pipeline, Is.Not.Null);
            Assert.That(AssetDatabase.GetAssetPath(pipeline), Is.EqualTo(ProjectSetup.PipelinePath));
            Assert.That(pipeline.supportsHDR, Is.False, "passthrough needs the alpha that HDR drops");
            Assert.That(pipeline.msaaSampleCount, Is.EqualTo(4));
        }

        [Test]
        public void TheStandInWorldHasItsOwnLayer()
        {
            Assert.That(LayerMask.NameToLayer(StandInWorld.LayerName), Is.EqualTo(ProjectSetup.StandInLayer));
        }

        [Test]
        public void TextMeshProHasItsFontsAndShaders()
        {
            Assert.That(AssetDatabase.FindAssets("t:TMP_Settings", new[] { "Assets" }), Is.Not.Empty);
        }
    }
}
