// Meta's Project Setup Tool report (Meta XR Core SDK), with the app's scene open so Meta's
// scene checks run too: cameras, passthrough, hands and body. A JSON file that lists every
// check with its level (Required, Recommended, Optional) and whether it passes:
//   Unity -batchmode -projectPath vr_app -buildTarget Android
//         -executeMethod ImmersiveFly.Vr.Editor.MetaSetupReport.Write -reportFile <file.json> -quit

using UnityEditor.SceneManagement;

namespace ImmersiveFly.Vr.Editor
{
    public static class MetaSetupReport
    {
        public static void Write()
        {
            EditorSceneManager.OpenScene(CockpitSceneBuilder.ScenePath);
            OVRProjectSetupCLI.GenerateProjectSetupReport();
        }
    }
}
