// Finds files in the repo, and checks JSON against the schemas in interfaces/.

using System;
using System.IO;
using System.Text.Json;
using Json.Schema;

namespace ImmersiveFly.Vr.Core.Tests
{
    internal static class Repo
    {
        /// <summary>The repo root: the first folder above the tests that has interfaces/.</summary>
        public static string Root
        {
            get
            {
                var folder = new DirectoryInfo(AppContext.BaseDirectory);
                while (folder != null && !Directory.Exists(Path.Combine(folder.FullName, "interfaces")))
                {
                    folder = folder.Parent;
                }
                if (folder == null)
                {
                    throw new DirectoryNotFoundException("No interfaces/ folder above the tests.");
                }
                return folder.FullName;
            }
        }

        public static string File(params string[] parts)
        {
            var all = new string[parts.Length + 1];
            all[0] = Root;
            Array.Copy(parts, 0, all, 1, parts.Length);
            return Path.Combine(all);
        }
    }

    internal static class Schemas
    {
        private static readonly Lazy<JsonSchema> Head = new Lazy<JsonSchema>(() => Load("head.schema.json"));
        private static readonly Lazy<JsonSchema> Telemetry = new Lazy<JsonSchema>(() => Load("telemetry.schema.json"));
        private static readonly Lazy<JsonSchema> Video = new Lazy<JsonSchema>(() => Load("video.schema.json"));

        public static bool HeadAccepts(string json)
        {
            return Accepts(Head.Value, json);
        }

        public static bool TelemetryAccepts(string json)
        {
            return Accepts(Telemetry.Value, json);
        }

        public static bool VideoAccepts(string json)
        {
            return Accepts(Video.Value, json);
        }

        private static JsonSchema Load(string name)
        {
            return JsonSchema.FromText(System.IO.File.ReadAllText(Repo.File("interfaces", name)));
        }

        private static bool Accepts(JsonSchema schema, string json)
        {
            using (var document = JsonDocument.Parse(json))
            {
                return schema.Evaluate(document.RootElement).IsValid;
            }
        }
    }
}
