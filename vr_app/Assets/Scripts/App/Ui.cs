// Small helpers that build the HUD's text and boxes in code, so the layout is plain C# that
// reads and reviews like the cockpit display's, instead of hundreds of objects in the scene.
//
// The panels are world-space canvases, measured in millimeters: one canvas unit is 1 mm,
// so a 30 unit tall text is 3 cm tall in the headset.

using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace ImmersiveFly.Vr.App
{
    internal static class Ui
    {
        public const float Millimeter = 0.001f;

        /// <summary>A canvas in the world, sizeMm wide and tall, facing the pilot from the
        /// -Z side, like a screen.</summary>
        public static RectTransform Canvas(Transform parent, string name, Vector2 sizeMm)
        {
            var go = new GameObject(name, typeof(RectTransform), typeof(Canvas), typeof(CanvasScaler));
            go.transform.SetParent(parent, false);
            var canvas = go.GetComponent<Canvas>();
            canvas.renderMode = RenderMode.WorldSpace;
            go.GetComponent<CanvasScaler>().dynamicPixelsPerUnit = 4;
            var rect = (RectTransform)go.transform;
            rect.sizeDelta = sizeMm;
            rect.localScale = Vector3.one * Millimeter;
            return rect;
        }

        /// <summary>A rectangle centered at positionMm, sizeMm big.</summary>
        public static RectTransform Rect(Transform parent, string name, Vector2 positionMm, Vector2 sizeMm)
        {
            var go = new GameObject(name, typeof(RectTransform));
            go.transform.SetParent(parent, false);
            var rect = (RectTransform)go.transform;
            rect.anchorMin = new Vector2(0.5f, 0.5f);
            rect.anchorMax = new Vector2(0.5f, 0.5f);
            rect.pivot = new Vector2(0.5f, 0.5f);
            rect.anchoredPosition = positionMm;
            rect.sizeDelta = sizeMm;
            return rect;
        }

        public static Image Box(Transform parent, string name, Vector2 positionMm, Vector2 sizeMm, Color color)
        {
            var image = Rect(parent, name, positionMm, sizeMm).gameObject.AddComponent<Image>();
            image.color = color;
            image.raycastTarget = false;
            return image;
        }

        public static TextMeshProUGUI Text(
            Transform parent,
            string name,
            Vector2 positionMm,
            Vector2 sizeMm,
            float heightMm,
            TextAlignmentOptions alignment,
            FontStyles style = FontStyles.Normal)
        {
            var text = Rect(parent, name, positionMm, sizeMm).gameObject.AddComponent<TextMeshProUGUI>();
            text.fontSize = heightMm;
            text.alignment = alignment;
            text.fontStyle = style;
            text.textWrappingMode = TextWrappingModes.NoWrap;
            // Text too long for its box is cut. (TextMesh Pro's default font has no "...".)
            text.overflowMode = TextOverflowModes.Truncate;
            text.raycastTarget = false;
            text.color = Palette.Primary;
            return text;
        }

        /// <summary>Set text and color only when they change, so TextMesh Pro does not
        /// rebuild its mesh every frame.</summary>
        public static void Show(TextMeshProUGUI text, string value, Color color)
        {
            if (text.text != value)
            {
                text.text = value;
            }
            if (text.color != color)
            {
                text.color = color;
            }
        }
    }
}
