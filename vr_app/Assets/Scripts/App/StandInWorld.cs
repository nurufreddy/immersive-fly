// The stand-in for the drone's camera (Core/StandIn.cs says why): a camera that sees a
// ground grid and the sky from where the drone is, pointed where the drone's camera points,
// drawn into a texture that VideoPanel shows.
//
// It lives on its own layer, StandInWorld, which the headset's camera does not draw, so the
// pilot never sees this ground around them. The ground stays under the stand-in camera and
// only its pattern moves, so the numbers Unity draws with stay small however far the drone
// flies.

using ImmersiveFly.Vr.Core;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace ImmersiveFly.Vr.App
{
    [DefaultExecutionOrder(10)]
    public sealed class StandInWorld : MonoBehaviour
    {
        public const string LayerName = "StandInWorld";

        // The grid texture covers 100 m: a strong line every 100 m, fine lines every 20 m.
        private const double TileM = 100;
        private const int TilePixels = 500;
        private const float GroundSizeM = 6000;

        [SerializeField]
        private CockpitApp app;

        [Tooltip("An unlit material (Universal Render Pipeline/Unlit), kept as an asset so its shader is in the build.")]
        [SerializeField]
        private Material groundMaterial;

        [SerializeField]
        private Vector2Int resolution = new Vector2Int(1280, 720);

        private readonly DeadReckoning _position = new DeadReckoning();
        private Camera _camera;
        private Material _material;
        private bool _visible = true;
        private bool _wanted = true;

        /// <summary>What the stand-in camera sees, for VideoPanel.</summary>
        public RenderTexture Texture { get; private set; }

        public Camera Camera => _camera;

        private void Awake()
        {
            var layer = LayerMask.NameToLayer(LayerName);
            if (layer < 0)
            {
                Debug.LogError("[Immersive Fly] The layer " + LayerName + " is missing. Run Immersive Fly > Configure Project.");
                enabled = false;
                return;
            }
            Texture = new RenderTexture(resolution.x, resolution.y, 24, RenderTextureFormat.ARGB32)
            {
                name = "StandInView",
                antiAliasing = 4,
            };
            Texture.Create();

            var cameraObject = new GameObject("StandInCamera") { layer = layer };
            cameraObject.transform.SetParent(transform, false);
            _camera = cameraObject.AddComponent<Camera>();
            _camera.targetTexture = Texture;
            _camera.cullingMask = 1 << layer;
            _camera.clearFlags = CameraClearFlags.SolidColor;
            _camera.backgroundColor = Palette.StandInSky;
            _camera.nearClipPlane = 0.05f;
            _camera.farClipPlane = 5000f;
            _camera.aspect = resolution.x / (float)resolution.y;
            // The picture fills the video panel, so the camera sees as wide an angle as the
            // panel takes up in the headset: things in it look their real size and direction.
            _camera.fieldOfView = Camera.HorizontalToVerticalFieldOfView(VideoPanel.HorizontalFovDegrees, _camera.aspect);
            // One picture for the panel, not one per eye: URP draws this camera without XR.
            var data = cameraObject.AddComponent<UniversalAdditionalCameraData>();
            data.allowXRRendering = false;
            data.renderPostProcessing = false;
            data.renderShadows = false;

            var ground = GameObject.CreatePrimitive(PrimitiveType.Quad);
            ground.name = "Ground";
            ground.layer = layer;
            Destroy(ground.GetComponent<Collider>());
            ground.transform.SetParent(transform, false);
            // A quad faces -Z; turned 90 degrees about X it lies flat, facing up, with its
            // texture's up (v) toward north (+Z) and its right (u) toward east (+X).
            ground.transform.localRotation = Quaternion.Euler(90f, 0f, 0f);
            ground.transform.localScale = new Vector3(GroundSizeM, GroundSizeM, 1f);
            _material = new Material(groundMaterial) { mainTexture = GridTexture() };
            _material.mainTextureScale = Vector2.one * (float)(GroundSizeM / TileM);
            var renderer = ground.GetComponent<MeshRenderer>();
            renderer.sharedMaterial = _material;
            renderer.shadowCastingMode = ShadowCastingMode.Off;
            renderer.receiveShadows = false;
        }

        /// <summary>Whether the view shows the video panel at all (the local view does not).</summary>
        public void SetVisible(bool visible)
        {
            _visible = visible;
            UpdateCamera();
        }

        /// <summary>Whether the video panel shows the stand-in picture (not while fly-video's
        /// pictures come).</summary>
        public void SetWanted(bool wanted)
        {
            _wanted = wanted;
            UpdateCamera();
        }

        /// <summary>The stand-in camera draws only when its picture is seen, to save the
        /// headset's GPU. Its position keeps up all the time, so it is right when it is needed.</summary>
        private void UpdateCamera()
        {
            var draw = _visible && _wanted;
            if (_camera != null && _camera.enabled != draw)
            {
                _camera.enabled = draw;
            }
        }

        private void Update()
        {
            var view = app.View;
            _position.Advance(view.Groundspeed.Live ? view.Groundspeed.Value : null, view.Heading.Value, Time.unscaledDeltaTime);
            var aim = StandInCamera.Aim(view);
            aim.UnityEuler(out var x, out var y, out var z);
            _camera.transform.localRotation = Quaternion.Euler((float)x, (float)y, (float)z);
            _camera.transform.localPosition = new Vector3(0f, (float)StandInCamera.Height(view), 0f);
            // The pattern moves under the drone: one tile of offset is one tile of travel.
            _position.Within(TileM, out var east, out var north);
            _material.mainTextureOffset = new Vector2((float)(east / TileM), (float)(north / TileM));
        }

        private void OnDestroy()
        {
            if (Texture != null)
            {
                Texture.Release();
                Destroy(Texture);
            }
            if (_material != null)
            {
                Destroy(_material.mainTexture);
                Destroy(_material);
            }
        }

        /// <summary>100 m of ground: fine lines every 20 m and a strong one every 100 m.</summary>
        private static Texture2D GridTexture()
        {
            var texture = new Texture2D(TilePixels, TilePixels, TextureFormat.RGBA32, true)
            {
                name = "StandInGrid",
                wrapMode = TextureWrapMode.Repeat,
                filterMode = FilterMode.Trilinear,
                anisoLevel = 8,
            };
            Color32 plain = Palette.StandInGround;
            Color32 minor = Palette.StandInGridMinor;
            Color32 major = Palette.StandInGridMajor;
            var pixels = new Color32[TilePixels * TilePixels];
            for (var y = 0; y < TilePixels; y++)
            {
                for (var x = 0; x < TilePixels; x++)
                {
                    var color = plain;
                    if (x % 100 < 2 || y % 100 < 2)
                    {
                        color = minor;
                    }
                    if (x < 4 || y < 4)
                    {
                        color = major;
                    }
                    pixels[y * TilePixels + x] = color;
                }
            }
            texture.SetPixels32(pixels);
            texture.Apply(true, true);
            return texture;
        }
    }
}
