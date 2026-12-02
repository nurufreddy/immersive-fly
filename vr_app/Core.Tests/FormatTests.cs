// HUD text, the same cases as the cockpit display (ground/cockpit_display/tests/format.test.ts),
// so the two screens show every value the same way.

using System.Linq;
using System.Text.RegularExpressions;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class FormatTests
    {
        private static double Rad(double degrees)
        {
            return UnityMath.Rad(degrees);
        }

        [Test]
        public void NeverShowsMinusZero()
        {
            Assert.That(Format.Fixed(-0.04, 1), Is.EqualTo("0.0"));
            Assert.That(Format.Fixed(-0.06, 1), Is.EqualTo("-0.1"));
        }

        [Test]
        public void SplitsReadoutsIntoALargeWholePartAndASmallDecimal()
        {
            void Check(double? value, string whole, string fraction)
            {
                var readout = Format.Readout(value);
                Assert.That(readout.Whole, Is.EqualTo(whole), $"{value}");
                Assert.That(readout.Fraction, Is.EqualTo(fraction), $"{value}");
            }

            Check(12.44, "12", ".4");
            Check(-3.26, "-3", ".3");
            Check(-0.04, "0", ".0");
            Check(999.94, "999", ".9");
            Check(999.96, "1000", string.Empty);
            Check(1234.4, "1234", string.Empty);
            Check(null, Format.Unknown, string.Empty);
        }

        [Test]
        public void SignsClimbRates()
        {
            Assert.That(Format.Signed(0.44), Is.EqualTo("+0.4"));
            Assert.That(Format.Signed(-1.24), Is.EqualTo("-1.2"));
            Assert.That(Format.Signed(0.04), Is.EqualTo("0.0"));
            Assert.That(Format.Signed(-0.04), Is.EqualTo("0.0"));
            Assert.That(Format.Signed(null), Is.EqualTo(Format.Unknown));
        }

        [Test]
        public void ShowsHeadingsWithThreeDigitsAnd360As000()
        {
            Assert.That(Format.Heading(0), Is.EqualTo("000"));
            Assert.That(Format.Heading(Rad(5)), Is.EqualTo("005"));
            Assert.That(Format.Heading(Rad(356.4)), Is.EqualTo("356"));
            Assert.That(Format.Heading(Rad(359.6)), Is.EqualTo("000"));
            Assert.That(Format.Heading(Rad(-4)), Is.EqualTo("356"));
            Assert.That(Format.Heading(null), Is.EqualTo(Format.Unknown));
        }

        [Test]
        public void ShowsPercentAndDurations()
        {
            Assert.That(Format.Percent(80), Is.EqualTo("80%"));
            Assert.That(Format.Percent(null), Is.EqualTo(Format.Unknown));
            Assert.That(Format.Duration(0.84), Is.EqualTo("0.8 s"));
            Assert.That(Format.Duration(3.36), Is.EqualTo("3.4 s"));
            Assert.That(Format.Duration(9.96), Is.EqualTo("10 s"));
            Assert.That(Format.Duration(12.4), Is.EqualTo("12 s"));
            Assert.That(Format.Duration(125), Is.EqualTo("2 min"));
        }

        [Test]
        public void RoundsHalvesUpLikeTheDisplay()
        {
            // JavaScript's Math.round, not C#'s round half to even.
            Assert.That(Format.RoundHalfUp(2.5), Is.EqualTo(3));
            Assert.That(Format.RoundHalfUp(3.5), Is.EqualTo(4));
            Assert.That(Format.RoundHalfUp(-2.5), Is.EqualTo(-2));
            Assert.That(Format.Percent(12.5), Is.EqualTo("13%"));
            Assert.That(Format.Duration(12.5), Is.EqualTo("13 s"));
        }

        [Test]
        public void ShowsAPositionInARecordingLikeAMediaPlayer()
        {
            Assert.That(Format.Clock(0), Is.EqualTo("0:00"));
            Assert.That(Format.Clock(83.9), Is.EqualTo("1:23"));
            Assert.That(Format.Clock(725), Is.EqualTo("12:05"));
            Assert.That(Format.Clock(3723), Is.EqualTo("1:02:03"));
            Assert.That(Format.Clock(-5), Is.EqualTo("0:00"));
        }

        [Test]
        public void SaysWhereTheCameraPointsInWords()
        {
            Assert.That(Format.CameraText(Rad(35), Rad(-20)), Is.EqualTo("35° right  ·  20° down"));
            Assert.That(Format.CameraText(Rad(-10), 0), Is.EqualTo("10° left"));
            Assert.That(Format.CameraText(0, Rad(15)), Is.EqualTo("15° up"));
            Assert.That(Format.CameraText(Rad(0.4), Rad(-0.4)), Is.EqualTo("Straight ahead"));
        }

        [Test, SetCulture("de-DE")]
        public void NumbersUseADecimalPointOnEveryHeadset()
        {
            // German writes 12,4. The HUD shows the same text everywhere.
            Assert.That(Format.Fixed(12.44, 1), Is.EqualTo("12.4"));
            Assert.That(Format.Readout(12.44).Fraction, Is.EqualTo(".4"));
            Assert.That(Format.Signed(-1.24), Is.EqualTo("-1.2"));
            Assert.That(Format.Duration(3.36), Is.EqualTo("3.4 s"));
        }

        // The ArduPlane mode names in pymavlink 2.4.50 (mavutil.mode_mapping_apm), as in the
        // display's tests.
        private static readonly string[] PymavlinkPlaneModes =
        {
            "MANUAL", "CIRCLE", "STABILIZE", "TRAINING", "ACRO", "FBWA", "FBWB", "CRUISE", "AUTOTUNE", "AUTO", "RTL",
            "LOITER", "TAKEOFF", "AVOID_ADSB", "GUIDED", "INITIALISING", "QSTABILIZE", "QHOVER", "QLOITER", "QLAND",
            "QRTL", "QAUTOTUNE", "QACRO", "THERMAL", "LOITERALTQLAND", "AUTOLAND",
        };

        [Test]
        public void DescribesTheModesWeFlyInPlainWords()
        {
            Assert.That(Format.ModeDescription("QHOVER"), Is.EqualTo("Hover, holds altitude"));
            Assert.That(Format.ModeDescription("QLAND"), Is.EqualTo("Landing straight down"));
            Assert.That(Format.ModeDescription("QRTL"), Is.EqualTo("Returning home to land"));
            Assert.That(Format.ModeDescription("RTL"), Is.EqualTo("Flying home to circle there"));
        }

        [Test]
        public void DescribesEveryArduPlaneModeExceptTheTwoTheDocsDoNotCover()
        {
            var missing = PymavlinkPlaneModes.Where(mode => Format.ModeDescription(mode) == null).ToArray();
            Assert.That(missing, Is.EqualTo(new[] { "AVOID_ADSB", "AUTOLAND" }));
            Assert.That(Format.ModeDescriptions.Keys, Is.SubsetOf(PymavlinkPlaneModes));
        }

        [Test]
        public void ShowsNothingForUnknownModeNames()
        {
            Assert.That(Format.ModeDescription("Mode(99)"), Is.Null);
            Assert.That(Format.ModeDescription("ToString"), Is.Null);
            Assert.That(Format.ModeDescription(null), Is.Null);
        }

        [Test]
        public void NamesTheVtolAndLandedStates()
        {
            Assert.That(Format.VtolText("multicopter"), Is.EqualTo("Multicopter"));
            Assert.That(Format.VtolText("fixed_wing"), Is.EqualTo("Fixed wing"));
            Assert.That(Format.VtolText("transition_to_fixed_wing"), Is.EqualTo("Transition to fixed wing"));
            Assert.That(Format.VtolText("transition_to_multicopter"), Is.EqualTo("Transition to multicopter"));
            Assert.That(Format.VtolText("undefined"), Is.Null);
            Assert.That(Format.VtolText(null), Is.Null);
            Assert.That(Format.LandedText("on_ground"), Is.EqualTo("On ground"));
            Assert.That(Format.LandedText("in_air"), Is.EqualTo("In air"));
            Assert.That(Format.LandedText("takeoff"), Is.EqualTo("Taking off"));
            Assert.That(Format.LandedText("landing"), Is.EqualTo("Landing"));
            Assert.That(Format.LandedText("undefined"), Is.Null);
        }

        [Test]
        public void HasTheSameModeDescriptionsAsTheDisplay()
        {
            // The display's list is the source; this catches the two drifting apart.
            var source = System.IO.File.ReadAllText(Repo.File("ground", "cockpit_display", "src", "format.ts"));
            foreach (var pair in Format.ModeDescriptions)
            {
                Assert.That(source, Does.Contain($"{pair.Key}: \"{pair.Value}\","), pair.Key);
            }
            var listed = source.Split('\n').Count(line => Regex.IsMatch(line, "^  [A-Z]+: \".*\",$"));
            Assert.That(listed, Is.EqualTo(Format.ModeDescriptions.Count));
        }
    }
}
