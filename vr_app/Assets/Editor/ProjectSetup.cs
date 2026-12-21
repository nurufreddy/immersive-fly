// The project's settings for the Quest 3, in one place that reads like a checklist. Run it
// from the menu (Immersive Fly > Configure Project) or in batch mode (vr_app/README.md).
// Running it again changes nothing.
//
// The values follow Meta's Project Setup Tool for the Quest (OVRProjectSetup, in the Meta
// XR Core SDK): its Required and Recommended checks for Android all pass. vr_app/README.md
// shows how to print Meta's own report to check.

using System.IO;
using System.Linq;
using ImmersiveFly.Vr.App;
using Meta.XR;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.XR.Management;
using UnityEditor.XR.Management.Metadata;
using UnityEditor.XR.OpenXR.Features;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.XR.Management;
using UnityEngine.XR.OpenXR;
using UnityEngine.XR.OpenXR.Features;
using UnityEngine.XR.OpenXR.Features.Interactions;
using UnityEngine.XR.OpenXR.Features.MetaQuestSupport;

namespace ImmersiveFly.Vr.Editor
{
    public static class ProjectSetup
    {
        public const string ApplicationId = "com.immersivefly.vr";
        public const string ProductName = "Immersive Fly";
        // Raise both for every APK that leaves this computer, so people can tell builds apart
        // and a headset installs the newer one over the older one.
        public const string Version = "0.9.0";
        public const int VersionCode = 3;

        /// <summary>The layer of the stand-in camera's world, which the headset does not draw.</summary>
        public const int StandInLayer = 8;

        public const string PipelinePath = "Assets/Settings/Quest_URP.asset";
        public const string RendererPath = "Assets/Settings/Quest_URP_Renderer.asset";

        // Meta's check: hand pinches no longer act as OVRInput buttons. The app does not use them.
        public const string NoPinchButtons = "OVR_DISABLE_HAND_PINCH_BUTTON_MAPPING";

        private const string TextMeshProResources = "Packages/com.unity.ugui/Package Resources/TMP Essential Resources.unitypackage";

        [MenuItem("Immersive Fly/Configure Project", priority = 1)]
        public static void Configure()
        {
            ImportTextMeshPro();
            Player();
            var pipeline = RenderPipeline();
            Quality(pipeline);
            Layers();
            Xr(BuildTargetGroup.Android);
            Xr(BuildTargetGroup.Standalone);
            Meta();
            NoSavedManifest();
            AssetDatabase.SaveAssets();
            Debug.Log("[Immersive Fly] Project configured for the Quest 3.");
        }

        /// <summary>The fonts and shaders TextMesh Pro draws text with. They come with Unity
        /// and are in git under Assets/TextMesh Pro. If they are missing, say how to get them
        /// back: AssetDatabase.ImportPackage does not finish in batch mode before Unity quits.</summary>
        private static void ImportTextMeshPro()
        {
            if (AssetDatabase.FindAssets("t:TMP_Settings", new[] { "Assets" }).Length > 0)
            {
                return;
            }
            throw new System.InvalidOperationException(
                "TextMesh Pro's resources are missing from Assets/TextMesh Pro. In the editor: Window > TextMeshPro > "
                + "Import TMP Essential Resources. From the command line: Unity -batchmode -projectPath vr_app -importPackage \""
                + Path.GetFullPath(TextMeshProResources) + "\" -quit");
        }

        private static void Player()
        {
            PlayerSettings.companyName = ProductName;
            PlayerSettings.productName = ProductName;
            PlayerSettings.bundleVersion = Version;
            PlayerSettings.SetApplicationIdentifier(NamedBuildTarget.Android, ApplicationId);
            PlayerSettings.Android.bundleVersionCode = VersionCode;

            // Quest: Android 12L (API 32) or newer, 64-bit ARM, which needs IL2CPP.
            PlayerSettings.Android.minSdkVersion = AndroidSdkVersions.AndroidApiLevel32;
            PlayerSettings.Android.targetSdkVersion = AndroidSdkVersions.AndroidApiLevel34;
            PlayerSettings.SetScriptingBackend(NamedBuildTarget.Android, ScriptingImplementation.IL2CPP);
            PlayerSettings.Android.targetArchitectures = AndroidArchitecture.ARM64;
            PlayerSettings.Android.applicationEntry = AndroidApplicationEntry.GameActivity;
            PlayerSettings.Android.preferredInstallLocation = AndroidPreferredInstallLocation.Auto;
            // The app talks to the bridge over the network, so it always asks for Internet access.
            PlayerSettings.Android.forceInternetPermission = true;
            // fly-video serves the camera pictures as plain http:// on the local network (there
            // is no certificate for a ground PC's address). UnityWebRequest refuses plain HTTP
            // unless this allows it. On the headset it fetches with Unity's own curl, which
            // Android's cleartext rule does not cover: that rule (Meta's network_sec_config.xml
            // in the APK says no plain HTTP) is for Android's Java network code, which the app
            // does not use (docs/video.md).
            PlayerSettings.insecureHttpOption = InsecureHttpOption.AlwaysAllowed;
            // Keep the network code (WebSocket and UDP) in the build.
            PlayerSettings.SetManagedStrippingLevel(NamedBuildTarget.Android, ManagedStrippingLevel.Minimal);

            // The Quest shows its own loading screen. With passthrough that screen shows the
            // room, and Meta does not allow Unity's splash on top of it.
            PlayerSettings.SplashScreen.show = false;

            PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.Android, false);
            PlayerSettings.SetGraphicsAPIs(BuildTarget.Android, new[] { GraphicsDeviceType.Vulkan });
            PlayerSettings.colorSpace = ColorSpace.Linear;
            PlayerSettings.graphicsJobs = true;
            PlayerSettings.graphicsJobMode = GraphicsJobMode.Legacy;
            PlayerSettings.stereoRenderingPath = StereoRenderingPath.Instancing;
            // Skinning on the CPU, as tested. Meta lists GPU skinning as optional, for apps the
            // CPU holds back; the only skinned meshes here are the two hands.
            PlayerSettings.gpuSkinning = false;
            EditorUserBuildSettings.androidBuildSubtarget = MobileTextureSubtarget.ASTC;

            AddDefine(NamedBuildTarget.Android, NoPinchButtons);
            AddDefine(NamedBuildTarget.Standalone, NoPinchButtons);

            // Both input systems: OpenXR reads controllers through the Input System package,
            // and DesktopLook reads the keyboard and mouse through the classic Input class.
            var player = new SerializedObject(AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/ProjectSettings.asset")[0]);
            player.FindProperty("activeInputHandler").intValue = 2;
            player.ApplyModifiedPropertiesWithoutUndo();
        }

        private static UniversalRenderPipelineAsset RenderPipeline()
        {
            var pipeline = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>(PipelinePath);
            if (pipeline == null)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(PipelinePath));
                pipeline = UniversalRenderPipelineAsset.Create();
                AssetDatabase.CreateAsset(pipeline, PipelinePath);
                // URP's own way to make a renderer, with its default post processing data.
                pipeline.LoadBuiltinRendererData();
                AssetDatabase.SaveAssets();
                var moved = AssetDatabase.MoveAsset("Assets/UniversalRenderer.asset", RendererPath);
                if (!string.IsNullOrEmpty(moved))
                {
                    throw new IOException("Could not move the URP renderer: " + moved);
                }
            }
            // Meta's recommendations for the Quest: no HDR, 4x MSAA, and no depth or opaque
            // copies of the picture, which cost GPU time the app does not need.
            pipeline.supportsHDR = false;
            pipeline.msaaSampleCount = 4;
            pipeline.supportsCameraDepthTexture = false;
            pipeline.supportsCameraOpaqueTexture = false;
            pipeline.renderScale = 1f;
            EditorUtility.SetDirty(pipeline);

            // Meta's recommendations for the renderer on Unity 6.3: no extra copy of the picture
            // unless needed, and post processing (the app uses none) kept in tile memory.
            var renderer = AssetDatabase.LoadAssetAtPath<UniversalRendererData>(RendererPath);
            renderer.intermediateTextureMode = IntermediateTextureMode.Auto;
            if (!renderer.rendererFeatures.Any(feature => feature is OnTilePostProcessFeature))
            {
                var onTile = ScriptableObject.CreateInstance<OnTilePostProcessFeature>();
                onTile.Create();
                onTile.name = "OnTilePostProcessFeature";
                renderer.rendererFeatures.Add(onTile);
                AssetDatabase.AddObjectToAsset(onTile, renderer);
            }
            renderer.postProcessData = null;
            EditorUtility.SetDirty(renderer);
            renderer.SetDirty();

            GraphicsSettings.defaultRenderPipeline = pipeline;
            return pipeline;
        }

        private static void Quality(UniversalRenderPipelineAsset pipeline)
        {
            var current = QualitySettings.GetQualityLevel();
            for (var level = 0; level < QualitySettings.names.Length; level++)
            {
                QualitySettings.SetQualityLevel(level, false);
                QualitySettings.renderPipeline = pipeline;
                QualitySettings.pixelLightCount = 1;
                QualitySettings.anisotropicFiltering = AnisotropicFiltering.Enable;
                QualitySettings.globalTextureMipmapLimit = 0;
            }
            QualitySettings.SetQualityLevel(current, false);
        }

        private static void Layers()
        {
            var tags = new SerializedObject(AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/TagManager.asset")[0]);
            var slot = tags.FindProperty("layers").GetArrayElementAtIndex(StandInLayer);
            if (slot.stringValue == StandInWorld.LayerName)
            {
                return;
            }
            if (!string.IsNullOrEmpty(slot.stringValue))
            {
                throw new System.InvalidOperationException(
                    "Layer " + StandInLayer + " is taken by \"" + slot.stringValue + "\". The stand-in world needs it.");
            }
            slot.stringValue = StandInWorld.LayerName;
            tags.ApplyModifiedPropertiesWithoutUndo();
        }

        /// <summary>OpenXR, with Meta's feature for the Meta XR Core SDK. Android is the Quest;
        /// Standalone is the editor on the ground PC, for the Meta XR Simulator.</summary>
        private static void Xr(BuildTargetGroup group)
        {
            EditorBuildSettings.TryGetConfigObject(XRGeneralSettings.settingsKey, out XRGeneralSettingsPerBuildTarget perTarget);
            if (perTarget == null)
            {
                Directory.CreateDirectory("Assets/XR");
                perTarget = ScriptableObject.CreateInstance<XRGeneralSettingsPerBuildTarget>();
                AssetDatabase.CreateAsset(perTarget, "Assets/XR/XRGeneralSettingsPerBuildTarget.asset");
                EditorBuildSettings.AddConfigObject(XRGeneralSettings.settingsKey, perTarget, true);
            }
            if (!perTarget.HasSettingsForBuildTarget(group))
            {
                perTarget.CreateDefaultSettingsForBuildTarget(group);
            }
            if (!perTarget.HasManagerSettingsForBuildTarget(group))
            {
                perTarget.CreateDefaultManagerSettingsForBuildTarget(group);
            }
            var general = perTarget.SettingsForBuildTarget(group);
            general.InitManagerOnStart = true;
            if (!general.Manager.activeLoaders.Any(loader => loader is OpenXRLoader))
            {
                XRPackageMetadataStore.AssignLoader(general.Manager, typeof(OpenXRLoader).FullName, group);
            }
            EditorUtility.SetDirty(general);
            EditorUtility.SetDirty(general.Manager);

            // Creates the OpenXR settings and an instance of every feature, if needed.
            FeatureHelpers.RefreshFeatures(group);
            var openXr = OpenXRSettings.GetSettingsForBuildTargetGroup(group);
            if (openXr == null)
            {
                throw new System.InvalidOperationException("OpenXR has no settings for " + group + ".");
            }
            openXr.renderMode = OpenXRSettings.RenderMode.SinglePassInstanced;
            // Every feature that Meta's Project Setup Tool may switch is set here, so running
            // this again always gives the tested setup.
            Set<MetaXRFeature>(openXr, true);
            Set<OculusTouchControllerProfile>(openXr, true);
            // Touch and near touch on the controllers' trigger and thumbstick. Meta's Project
            // Setup Tool recommends it with the Touch profile; it needs OpenXR 1.17 or newer.
            Set<OculusTouchControllerProximityProfile>(openXr, true);
            // Fixed foveation: Meta's default in its "Meta XR" feature group.
            Set<MetaXRFoveationFeature>(openXr, true);
            // The Quest 3 has no eye tracking.
            Set<MetaXREyeTrackedFoveationFeature>(openXr, false);
            // SpaceWarp renders every other frame and has the headset make up the rest from
            // motion vectors, which this app does not draw. Meta lists it as optional; off.
            Set<SpaceWarpFeature>(openXr, false);
            Set<MetaXRSpaceWarp>(openXr, false);
            if (group == BuildTargetGroup.Android)
            {
                Set<MetaQuestFeature>(openXr, true);
                Set<MetaXRSubsampledLayout>(openXr, true);
            }
            EditorUtility.SetDirty(openXr);
        }

        private static void Set<T>(OpenXRSettings settings, bool enabled)
            where T : OpenXRFeature
        {
            var feature = settings.GetFeature<T>();
            if (feature == null)
            {
                if (!enabled)
                {
                    return; // not on this platform (SpaceWarp is Android only), so it is off
                }
                throw new System.InvalidOperationException("OpenXR has no " + typeof(T).Name + ".");
            }
            feature.enabled = enabled;
            EditorUtility.SetDirty(feature);
        }

        /// <summary>Meta's SDK writes the Android manifest at build time from these settings.
        /// Its Project Setup Tool can also save a copy in Assets/Plugins/Android, which then
        /// has to be kept in step by hand, so this removes it.</summary>
        private static void NoSavedManifest()
        {
            const string manifest = "Assets/Plugins/Android/AndroidManifest.xml";
            if (!File.Exists(manifest))
            {
                return;
            }
            AssetDatabase.DeleteAsset(manifest);
            foreach (var folder in new[] { "Assets/Plugins/Android", "Assets/Plugins" })
            {
                if (AssetDatabase.IsValidFolder(folder) && Directory.GetFileSystemEntries(folder).Length == 0)
                {
                    AssetDatabase.DeleteAsset(folder);
                }
            }
            Debug.Log("[Immersive Fly] Removed " + manifest + ": Meta's SDK writes the manifest when it builds.");
        }

        /// <summary>Meta's project config: what the app uses, written into the Android
        /// manifest. Hands and body are tracked to show them; passthrough is the local view.</summary>
        private static void Meta()
        {
            var config = OVRProjectConfig.CachedProjectConfig;
            config.handTrackingSupport = OVRProjectConfig.HandTrackingSupport.ControllersAndHands;
            config.bodyTrackingSupport = OVRProjectConfig.FeatureSupport.Supported;
            config.insightPassthroughSupport = OVRProjectConfig.FeatureSupport.Supported;
            // The Quest's loading screen shows the room, as Meta requires for passthrough apps.
            config.systemLoadingScreenBackground = OVRProjectConfig.SystemLoadingScreenBackground.ContextualPassthrough;
            OVRProjectConfig.CommitProjectConfig(config);
        }

        private static void AddDefine(NamedBuildTarget target, string define)
        {
            var defines = PlayerSettings.GetScriptingDefineSymbols(target)
                .Split(';')
                .Where(d => d.Length > 0)
                .ToList();
            if (!defines.Contains(define))
            {
                defines.Add(define);
                PlayerSettings.SetScriptingDefineSymbols(target, string.Join(";", defines));
            }
        }
    }
}
