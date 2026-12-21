// The scene that CockpitSceneBuilder made: every part is there and connected. A reference
// that went missing would otherwise only show as a NullReferenceException in the headset.

using System.Linq;
using ImmersiveFly.Vr.App;
using ImmersiveFly.Vr.Editor;
using NUnit.Framework;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace ImmersiveFly.Vr.EditModeTests
{
    public class CockpitSceneTests
    {
        [OneTimeSetUp]
        public void OpenTheScene()
        {
            EditorSceneManager.OpenScene(CockpitSceneBuilder.ScenePath);
        }

        private static T One<T>()
            where T : Object
        {
            var found = Object.FindObjectsByType<T>(FindObjectsInactive.Include, FindObjectsSortMode.None);
            Assert.That(found.Length, Is.EqualTo(1), typeof(T).Name);
            return found[0];
        }

        private static Object Reference(Object owner, string field)
        {
            var property = new SerializedObject(owner).FindProperty(field);
            Assert.That(property, Is.Not.Null, owner.GetType().Name + "." + field + " is not a serialized field");
            return property.objectReferenceValue;
        }

        [Test]
        public void TheSceneIsTheOnlySceneInTheBuild()
        {
            Assert.That(EditorBuildSettings.scenes.Select(s => s.path), Is.EqualTo(new[] { CockpitSceneBuilder.ScenePath }));
        }

        [Test]
        public void EveryScriptIsConnected()
        {
            var app = One<CockpitApp>();
            var rig = One<OVRCameraRig>();
            var eye = rig.transform.Find("TrackingSpace/CenterEyeAnchor");
            var head = One<HeadTracking>();
            Assert.That(Reference(head, "head"), Is.EqualTo(eye));
            Assert.That(Reference(head, "app"), Is.EqualTo(app));
            Assert.That(Reference(One<DesktopLook>(), "rig"), Is.EqualTo(rig.transform));

            var views = One<ViewSwitch>();
            Assert.That(Reference(views, "passthrough"), Is.EqualTo(One<OVRPassthroughLayer>()));
            Assert.That(Reference(views, "videoPanel"), Is.EqualTo(One<VideoPanel>().gameObject));
            Assert.That(Reference(views, "standIn"), Is.EqualTo(One<StandInWorld>()));
            Assert.That(Reference(views, "instruments"), Is.EqualTo(One<InstrumentPanel>()));
            Assert.That(Reference(views, "leftHand"), Is.Not.Null);
            Assert.That(Reference(views, "rightHand"), Is.Not.Null);

            Assert.That(Reference(One<StandInWorld>(), "app"), Is.EqualTo(app));
            Assert.That(Reference(One<StandInWorld>(), "groundMaterial"), Is.Not.Null);
            Assert.That(Reference(One<VideoPanel>(), "app"), Is.EqualTo(app));
            Assert.That(Reference(One<VideoPanel>(), "standIn"), Is.EqualTo(One<StandInWorld>()));
            Assert.That(Reference(One<VideoPanel>(), "feed"), Is.EqualTo(One<VideoFeed>()));
            Assert.That(Reference(One<VideoFeed>(), "app"), Is.EqualTo(app));
            Assert.That(One<VideoFeed>().gameObject, Is.EqualTo(app.gameObject), "the feed runs in both views, like the telemetry");
            Assert.That(Reference(One<InstrumentPanel>(), "app"), Is.EqualTo(app));
            Assert.That(Reference(One<InstrumentPanel>(), "headTracking"), Is.EqualTo(head));
            Assert.That(Reference(One<BodyMirror>(), "body"), Is.EqualTo(One<OVRBody>().GetComponent<OVRSkeleton>()));
        }

        [Test]
        public void TheHeadsetIsSetUpForASeatedPilotWithPassthrough()
        {
            var manager = One<OVRManager>();
            var serialized = new SerializedObject(manager);
            Assert.That(serialized.FindProperty("_trackingOriginType").intValue, Is.EqualTo((int)OVRManager.TrackingOrigin.EyeLevel));
            Assert.That(manager.isInsightPassthroughEnabled, Is.True);
            Assert.That(serialized.FindProperty("requestBodyTrackingPermissionOnStartup").boolValue, Is.True);

            var camera = One<OVRCameraRig>().transform.Find("TrackingSpace/CenterEyeAnchor").GetComponent<Camera>();
            Assert.That(camera.backgroundColor.a, Is.EqualTo(0f), "passthrough shows only where the background is transparent");
            Assert.That(camera.cullingMask & (1 << ProjectSetup.StandInLayer), Is.EqualTo(0), "the headset must not draw the stand-in world");
        }

        [Test]
        public void BothHandsAreTrackedEachOnItsOwnSide()
        {
            var hands = Object.FindObjectsByType<OVRHand>(FindObjectsSortMode.None);
            Assert.That(hands.Length, Is.EqualTo(2));
            var sides = hands.Select(h => new SerializedObject(h).FindProperty("HandType").intValue).OrderBy(v => v).ToArray();
            Assert.That(sides, Is.EqualTo(new[] { (int)OVRHand.Hand.HandLeft, (int)OVRHand.Hand.HandRight }));
            var rig = One<OVRCameraRig>().transform;
            foreach (var hand in hands)
            {
                var side = (OVRHand.Hand)new SerializedObject(hand).FindProperty("HandType").intValue;
                var anchor = side == OVRHand.Hand.HandLeft ? "LeftHandAnchor" : "RightHandAnchor";
                Assert.That(hand.transform.parent, Is.EqualTo(rig.Find("TrackingSpace/" + anchor)));
            }
        }

        [Test]
        public void TheBodyIsDrawnWithAUrpMaterial()
        {
            // The hands have their own skeleton renderers too, turned off; Meta's hand mesh
            // draws them.
            var renderer = One<OVRBody>().GetComponent<OVRSkeletonRenderer>();
            Assert.That(renderer, Is.Not.Null);
            Assert.That(renderer.enabled, Is.True);
            foreach (var field in new[] { "_skeletonMaterial", "_capsuleMaterial", "_systemGestureMaterial" })
            {
                var material = (Material)Reference(renderer, field);
                Assert.That(material, Is.Not.Null, field);
                Assert.That(material.shader.name, Is.EqualTo("Universal Render Pipeline/Unlit"), field);
            }
        }
    }
}
