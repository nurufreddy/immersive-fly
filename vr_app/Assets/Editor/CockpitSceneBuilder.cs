// Builds the app's scene, Assets/Scenes/Cockpit.unity, from code: the headset (Meta's
// OVRCameraRig), the hands, the body mirror, the instruments, the video panel with its feed
// from fly-video, the stand-in world, and the scripts, connected to each other. Run it from
// the menu (Immersive Fly > Build Cockpit Scene) or in batch mode (vr_app/README.md).
//
// The scene is in git so anyone can open it, and this builder is what made it: to change the
// scene, change the builder and run it again, so the two never disagree.
//
// Positions are from the pilot's eyes: the tracking origin is at eye level (EyeLevel), +Z is
// straight ahead, +Y is up, and one unit is one meter.

using System.IO;
using ImmersiveFly.Vr.App;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.SceneManagement;

namespace ImmersiveFly.Vr.Editor
{
    public static class CockpitSceneBuilder
    {
        public const string ScenePath = "Assets/Scenes/Cockpit.unity";
        public const string GroundMaterialPath = "Assets/Materials/StandInGround.mat";
        public const string BodyMaterialPath = "Assets/Materials/Body.mat";

        private const string MetaPrefabs = "Packages/com.meta.xr.sdk.core/Prefabs/";
        private const string UnlitShader = "Universal Render Pipeline/Unlit";

        // The instruments sit like a dashboard: 32 degrees below straight ahead, 0.95 m away,
        // facing the eyes, below the bottom of the video panel (19 degrees down).
        private const float InstrumentsDownDegrees = 32f;
        private const float InstrumentsDistanceM = 0.95f;

        // The body mirror: in front and to the right, low, facing the pilot, 40% size.
        private static readonly Vector3 BodyMirrorPosition = new Vector3(0.75f, -0.30f, 1.25f);
        private const float BodyMirrorScale = 0.4f;

        [MenuItem("Immersive Fly/Build Cockpit Scene", priority = 2)]
        public static void Build()
        {
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            Lighting();

            var rig = Rig(out var eyeCamera);
            var leftHand = Hand(rig.transform.Find("TrackingSpace/LeftHandAnchor"), OVRHand.Hand.HandLeft);
            var rightHand = Hand(rig.transform.Find("TrackingSpace/RightHandAnchor"), OVRHand.Hand.HandRight);
            var passthrough = rig.AddComponent<OVRPassthroughLayer>();

            var cockpit = new GameObject("Cockpit").transform;

            var root = new GameObject("Immersive Fly");
            var app = root.AddComponent<CockpitApp>();
            var feed = root.AddComponent<VideoFeed>();
            var head = root.AddComponent<HeadTracking>();
            var look = root.AddComponent<DesktopLook>();
            var views = root.AddComponent<ViewSwitch>();

            var standIn = new GameObject("StandInWorld").AddComponent<StandInWorld>();

            var videoObject = new GameObject("VideoPanel");
            videoObject.transform.SetParent(cockpit, false);
            var video = videoObject.AddComponent<VideoPanel>();

            var instrumentsObject = new GameObject("Instruments");
            instrumentsObject.transform.SetParent(cockpit, false);
            var down = Quaternion.Euler(InstrumentsDownDegrees, 0f, 0f);
            instrumentsObject.transform.localRotation = down;
            instrumentsObject.transform.localPosition = down * new Vector3(0f, 0f, InstrumentsDistanceM);
            var instruments = instrumentsObject.AddComponent<InstrumentPanel>();

            var body = MakeBodyMirror(cockpit, out var bodySkeleton);

            Set(head, "head", rig.transform.Find("TrackingSpace/CenterEyeAnchor"));
            Set(head, "app", app);
            Set(look, "rig", rig.transform);
            Set(views, "passthrough", passthrough);
            Set(views, "videoPanel", videoObject);
            Set(views, "standIn", standIn);
            Set(views, "instruments", instruments);
            Set(views, "leftHand", leftHand);
            Set(views, "rightHand", rightHand);
            Set(standIn, "app", app);
            Set(standIn, "groundMaterial", UnlitMaterial(GroundMaterialPath, Color.white));
            Set(feed, "app", app);
            Set(video, "app", app);
            Set(video, "standIn", standIn);
            Set(video, "feed", feed);
            Set(instruments, "app", app);
            Set(instruments, "headTracking", head);
            Set(body, "body", bodySkeleton);

            Directory.CreateDirectory(Path.GetDirectoryName(ScenePath));
            if (!EditorSceneManager.SaveScene(scene, ScenePath))
            {
                throw new IOException("Could not save " + ScenePath + ".");
            }
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            AssetDatabase.SaveAssets();
            Debug.Log("[Immersive Fly] Built " + ScenePath + ".");
        }

        private static void Lighting()
        {
            // Everything is unlit except Meta's hands, which need a light and some ambient.
            RenderSettings.skybox = null;
            RenderSettings.ambientMode = AmbientMode.Flat;
            RenderSettings.ambientLight = new Color(0.45f, 0.46f, 0.5f);
            var light = new GameObject("Light").AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 1f;
            light.shadows = LightShadows.None;
            light.transform.rotation = Quaternion.Euler(50f, -30f, 0f);
        }

        /// <summary>Meta's camera rig: the headset's cameras, and anchors for the head and
        /// hands. OVRManager, on the same object, runs the Meta XR Core SDK.</summary>
        private static GameObject Rig(out Camera eyeCamera)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(MetaPrefabs + "OVRCameraRig.prefab");
            var rig = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            rig.name = "OVRCameraRig";

            var manager = rig.GetComponent<OVRManager>();
            // The origin at the eyes when the app starts or the pilot recenters: the panels are
            // placed from there, so they suit a seated pilot of any height.
            Set(manager, "_trackingOriginType", (int)OVRManager.TrackingOrigin.EyeLevel);
            // Passthrough is the local view. It must be on at start to be shown later.
            manager.isInsightPassthroughEnabled = true;
            Set(manager, "requestBodyTrackingPermissionOnStartup", true);
            // Meta's recommendation: lower the resolution a little when the GPU is busy, raise
            // it when there is time to spare, with Meta's own limits.
            manager.enableDynamicResolution = true;
            manager.quest2MinDynamicResolutionScale = 0.7f;
            manager.quest2MaxDynamicResolutionScale = 1.3f;
            manager.quest3MinDynamicResolutionScale = 0.7f;
            manager.quest3MaxDynamicResolutionScale = 1.6f;
            EditorUtility.SetDirty(manager);

            eyeCamera = rig.transform.Find("TrackingSpace/CenterEyeAnchor").GetComponent<Camera>();
            // Transparent, so passthrough shows behind the app in the local view. In the remote
            // view passthrough is hidden and the headset shows black there.
            eyeCamera.clearFlags = CameraClearFlags.SolidColor;
            eyeCamera.backgroundColor = Color.clear;
            // The headset never draws the stand-in camera's world.
            eyeCamera.cullingMask = ~(1 << ProjectSetup.StandInLayer);
            eyeCamera.nearClipPlane = 0.05f;
            if (!eyeCamera.TryGetComponent(out UniversalAdditionalCameraData data))
            {
                data = eyeCamera.gameObject.AddComponent<UniversalAdditionalCameraData>();
            }
            data.renderPostProcessing = false;
            return rig;
        }

        /// <summary>One of Meta's tracked hands, set up the way Meta's Hand Tracking building
        /// block does it, for this project's hand skeleton (OpenXR's).</summary>
        private static OVRSkeleton Hand(Transform anchor, OVRHand.Hand side)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(MetaPrefabs + "OVRHandPrefab.prefab");
            var hand = (GameObject)PrefabUtility.InstantiatePrefab(prefab, anchor);
            hand.name = side == OVRHand.Hand.HandLeft ? "LeftHand" : "RightHand";
            var version = OVRRuntimeSettings.Instance.HandSkeletonVersion;
            Set(hand.GetComponent<OVRHand>(), "HandType", (int)side);
            Set(hand.GetComponent<OVRSkeleton>(), "_skeletonType", (int)side.AsSkeletonType(version));
            Set(hand.GetComponent<OVRMesh>(), "_meshType", (int)side.AsMeshType(version));
            return hand.GetComponent<OVRSkeleton>();
        }

        /// <summary>The body mirror: OVRBody reads the upper body, OVRSkeleton places the
        /// joints under the mirror's transform (turned to face the pilot, flipped like a
        /// mirror, and small), and OVRSkeletonRenderer draws them.</summary>
        private static BodyMirror MakeBodyMirror(Transform cockpit, out OVRSkeleton skeleton)
        {
            var mirror = new GameObject("BodyMirror");
            mirror.transform.SetParent(cockpit, false);
            mirror.transform.localPosition = BodyMirrorPosition;
            mirror.transform.localRotation = Quaternion.Euler(0f, 180f, 0f);
            mirror.transform.localScale = new Vector3(-BodyMirrorScale, BodyMirrorScale, BodyMirrorScale);

            var body = new GameObject("Body");
            body.transform.SetParent(mirror.transform, false);
            body.AddComponent<OVRBody>();
            skeleton = body.AddComponent<OVRSkeleton>();
            Set(skeleton, "_skeletonType", (int)OVRSkeleton.SkeletonType.Body);
            var renderer = body.AddComponent<OVRSkeletonRenderer>();
            // URP materials: the renderer's own default ("Diffuse") is not in a URP build.
            var material = UnlitMaterial(BodyMaterialPath, new Color(0.39f, 0.82f, 1f));
            Set(renderer, "_skeletonMaterial", material);
            Set(renderer, "_capsuleMaterial", material);
            Set(renderer, "_systemGestureMaterial", material);
            return mirror.AddComponent<BodyMirror>();
        }

        private static Material UnlitMaterial(string path, Color color)
        {
            var material = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (material == null)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                material = new Material(Shader.Find(UnlitShader));
                AssetDatabase.CreateAsset(material, path);
            }
            material.color = color;
            EditorUtility.SetDirty(material);
            return material;
        }

        private static void Set(Object target, string property, Object value)
        {
            var serialized = new SerializedObject(target);
            Find(serialized, target, property).objectReferenceValue = value;
            serialized.ApplyModifiedPropertiesWithoutUndo();
        }

        private static void Set(Object target, string property, int value)
        {
            var serialized = new SerializedObject(target);
            Find(serialized, target, property).intValue = value;
            serialized.ApplyModifiedPropertiesWithoutUndo();
        }

        private static void Set(Object target, string property, bool value)
        {
            var serialized = new SerializedObject(target);
            Find(serialized, target, property).boolValue = value;
            serialized.ApplyModifiedPropertiesWithoutUndo();
        }

        private static SerializedProperty Find(SerializedObject serialized, Object target, string property)
        {
            var found = serialized.FindProperty(property);
            if (found == null)
            {
                // A renamed field in Meta's SDK or ours: stop here instead of saving a scene
                // with something missing.
                throw new FieldNotFound(target.GetType().Name, property);
            }
            return found;
        }

        private sealed class FieldNotFound : System.Exception
        {
            public FieldNotFound(string type, string field)
                : base(type + " has no serialized field \"" + field + "\".")
            {
            }
        }
    }
}
