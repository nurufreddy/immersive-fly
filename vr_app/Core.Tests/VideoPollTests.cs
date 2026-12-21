// Asking fly-video for pictures: the address of the next request, and whether the video is
// live, late or lost.

using System;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    public class VideoPollTests
    {
        private static VideoFrameHeader Header(string session, long sequence)
        {
            return new VideoFrameHeader
            {
                Session = session,
                Sequence = sequence,
                Source = "sim",
                Width = 960,
                Height = 540,
                FovHRad = 1.11701,
            };
        }

        [Test]
        public void FirstAsksForAnyPictureThenForTheNextOne()
        {
            var poll = new VideoPoll("http://192.168.1.189:8768");
            Assert.That(poll.NextUrl, Is.EqualTo("http://192.168.1.189:8768/frame.jpg?wait=2"));
            poll.Received(Header("3f784d863134daf0", 183), 10.0);
            Assert.That(poll.NextUrl, Is.EqualTo("http://192.168.1.189:8768/frame.jpg?after=183&session=3f784d863134daf0&wait=2"));
            Assert.That(poll.Pictures, Is.EqualTo(1));
        }

        [Test]
        public void FollowsANewRunOfFlyVideo()
        {
            // fly-video restarted: its numbers begin again at 1, with a new session.
            var poll = new VideoPoll("http://127.0.0.1:8768/");
            poll.Received(Header("aaaa", 5000), 1.0);
            poll.Received(Header("bbbb", 1), 2.0);
            Assert.That(poll.NextUrl, Is.EqualTo("http://127.0.0.1:8768/frame.jpg?after=1&session=bbbb&wait=2"));
        }

        [Test]
        public void EscapesTheSessionInTheAddress()
        {
            var poll = new VideoPoll("http://127.0.0.1:8768");
            poll.Received(Header("a b&c", 2), 1.0);
            Assert.That(poll.NextUrl, Is.EqualTo("http://127.0.0.1:8768/frame.jpg?after=2&session=a%20b%26c&wait=2"));
        }

        [TestCase("ws://127.0.0.1:8768")]
        [TestCase("127.0.0.1:8768")]
        [TestCase("")]
        public void NeedsAnHttpAddress(string url)
        {
            Assert.Throws<ArgumentException>(() => new VideoPoll(url));
        }

        [Test]
        public void IsLiveThenLateThenLost()
        {
            var poll = new VideoPoll("http://127.0.0.1:8768");
            Assert.That(poll.State(0), Is.EqualTo(VideoState.Waiting));
            Assert.That(poll.AgeS(0), Is.Null);
            poll.Received(Header("s", 1), 100.0);
            Assert.That(poll.State(100.0), Is.EqualTo(VideoState.Live));
            Assert.That(poll.State(100.49), Is.EqualTo(VideoState.Live));
            Assert.That(poll.State(100.5), Is.EqualTo(VideoState.Late));
            Assert.That(poll.State(101.49), Is.EqualTo(VideoState.Late));
            Assert.That(poll.State(101.5), Is.EqualTo(VideoState.Lost));
            Assert.That(poll.AgeS(102.0), Is.EqualTo(2.0).Within(1e-9));
            poll.Received(Header("s", 2), 200.0);
            Assert.That(poll.State(200.0), Is.EqualTo(VideoState.Live));
        }

        [Test]
        public void FailuresWaitASecondAndSayWhy()
        {
            var poll = new VideoPoll("http://127.0.0.1:8768");
            Assert.That(poll.Failed("Cannot connect to destination host"), Is.EqualTo(1.0));
            Assert.That(poll.Problem, Is.EqualTo("Cannot connect to destination host"));
            Assert.That(poll.Failures, Is.EqualTo(1));
            Assert.That(poll.State(50), Is.EqualTo(VideoState.Waiting), "no picture yet, whatever failed");
            Assert.That(poll.NextUrl, Is.EqualTo("http://127.0.0.1:8768/frame.jpg?wait=2"));

            poll.Failed(null);
            Assert.That(poll.Problem, Is.EqualTo("The request failed."));

            poll.Received(Header("s", 1), 60.0);
            Assert.That(poll.Problem, Is.Null, "a picture clears the problem");
        }

        [Test]
        public void NoPictureInTheWaitIsWorthALogLine()
        {
            var poll = new VideoPoll("http://127.0.0.1:8768");
            poll.Received(Header("s", 9), 1.0);
            poll.NoPicture();
            Assert.That(poll.Problem, Is.EqualTo("fly-video made no picture for 2.0 s."));
            Assert.That(poll.NextUrl, Does.Contain("after=9&session=s"), "the next request asks for the same next picture");
        }
    }
}
