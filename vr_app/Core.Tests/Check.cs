// Small helpers for the tests.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using NUnit.Framework;

namespace ImmersiveFly.Vr.Core.Tests
{
    internal static class Check
    {
        /// <summary>NUnit 4 has Assert.Throws for TestDelegate (obsolete) and for Action; C# 9
        /// cannot choose between them for a lambda, so this takes only an Action.</summary>
        public static T Throws<T>(Action code)
            where T : Exception
        {
            return Assert.Throws<T>(code);
        }

        /// <summary>Ask done every 10 ms until it says yes, or fail after the timeout.</summary>
        public static void Eventually(Func<bool> done, string what, double timeoutS = 5)
        {
            var clock = Stopwatch.StartNew();
            while (!done())
            {
                if (clock.Elapsed.TotalSeconds > timeoutS)
                {
                    Assert.Fail($"Gave up after {timeoutS} s waiting for: {what}");
                }
                Thread.Sleep(10);
            }
        }
    }

    /// <summary>Collects what a TelemetryClient hands over, in order.</summary>
    internal sealed class Received
    {
        public readonly List<SocketStatus> Statuses = new List<SocketStatus>();
        public readonly List<string> Messages = new List<string>();

        /// <summary>Everything, in order: SocketStatus values and message texts.</summary>
        public readonly List<object> All = new List<object>();

        public void Poll(TelemetryClient client)
        {
            client.Poll(
                status =>
                {
                    Statuses.Add(status);
                    All.Add(status);
                },
                message =>
                {
                    Messages.Add(message);
                    All.Add(message);
                });
        }

        public int Count(SocketStatus status)
        {
            return Statuses.FindAll(s => s == status).Count;
        }
    }
}
