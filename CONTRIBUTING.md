# Contributing

## Flow

1. Work starts from a GitHub issue with a label (`telemetry`, `controls`, `vr`, `chair`, `sim`, `docs`) and a milestone.
2. Update `main` and create a branch:

   ```bash
   git checkout main
   git pull
   git checkout -b m1-sitl-docker
   ```

3. Commit in small steps, then push the branch:

   ```bash
   git push -u origin m1-sitl-docker
   ```

4. Open a pull request into `main`. Fill in the template, and link the issue with `Closes #<number>` so it closes on merge.
5. Wait for CI to pass. `main` is protected: nobody pushes to it directly, and every change needs a pull request with passing CI.
6. Merge with **Squash and merge**, then delete the branch on GitHub.
7. Update your local copy:

   ```bash
   git checkout main
   git pull
   git branch -D m1-sitl-docker
   ```

   `-D` is needed because a squash merge creates a new commit, so git cannot tell that the branch was merged.

## Branch names

Lowercase words joined by hyphens.

| Work | Pattern | Example |
|---|---|---|
| Milestone | `m<number>-<topic>` | `m1-sitl-docker` |
| Bug fix | `fix-<topic>` | `fix-battery-unknown` |
| Docs only | `docs-<topic>` | `docs-sim-ports` |

## Commit messages

- Write the subject as a command: "Add ArduPilot SITL quadplane in Docker", not "Added" or "Adds".
- Start with a capital letter, skip the final period, and keep it under 72 characters.
- If the change needs context, add a blank line and a short body that says what changed and why.

## Pull requests

- One topic per pull request. Smaller is easier to review.
- Add or update tests with every code change.
- Say how to test it.
- Update the README of any folder you change, and CLAUDE.md if a team rule changes.

## CI

CI runs on every pull request and on every push to `main`. The `CI OK` job is the one required check: it passes only when every other job passed or was skipped. A new job only blocks merges after it is added to the `needs` list of `CI OK` in `.github/workflows/ci.yml`.

Checks today:

- Repo checks: no em dashes or en dashes in tracked text files (TextMesh Pro's resources in `vr_app`, copied from Unity unchanged, are left out).
- Integration (amd64 and arm64): builds the simulator, bridge, cockpit display and video images natively, starts them in compose, runs `sim/smoke_test.py` on ports 5760 and 5762, then the live bridge test (WebSocket frames checked against `interfaces/telemetry.schema.json`), then the live controls test (stick packets into the simulator through the bridge, and back to the radio on silence, failsafe and stop), then the live head tracking test (head packets turn the simulated gimbal, which is centered again on silence, a lost head and a stop), then the live video test (fly-video's pictures follow the gimbal and come back to the nose, with every header checked against `interfaces/video.schema.json`), checks that the bridge wrote its log, and checks that nginx serves the cockpit display. Then it stops the simulator and the bridge, starts fly-replay on the log the bridge wrote, and runs the live test against the replay. It only runs when `sim/`, `ground/bridge/`, `ground/cockpit_display/`, `ground/video/`, `interfaces/`, `compose.yaml` or the CI workflow change, and a GitHub Actions cache keeps rebuilds short.
- Bridge (Python): in `ground/bridge`, installs the packages locked in `uv.lock`, then runs ruff (lint and format check) and pytest. Runs on every change.
- Controls (Python): the same for fly-controls and fly-look in `ground/controls`. Its tests use pretend devices and a pseudo-terminal, so no joystick or keyboard is needed. Runs on every change.
- Video (Python): the same for fly-video in `ground/video`. Its tests use a pretend bridge, so no simulator is needed. Runs on every change.
- VR app core (C#): in `vr_app/Core.Tests`, installs the packages locked in `packages.lock.json`, then runs `dotnet format` (formatting check) and the NUnit tests of the VR app's core logic, and checks that the Unity project still says Unity 6000.3.31f1 and pins every package version. No Unity is needed. Runs on every change. CI does not run Unity itself (it needs a license there), so run the Unity tests below before you push a change to `vr_app`.
- Cockpit display (web): in `ground/cockpit_display`, installs the packages locked in `package-lock.json`, then runs Biome (lint and format check), the TypeScript type check, the Vitest tests and the build. Runs on every change.

Run the Python checks locally before you push, in `ground/bridge`, `ground/controls` and `ground/video`:

```bash
cd ground/bridge     # or ground/controls, or ground/video
uv run ruff check
uv run ruff format --check
uv run pytest
```

And the cockpit display checks:

```bash
cd ground/cockpit_display
npm run lint
npm run typecheck
npm test
npm run build
```

And the VR app core checks, with the .NET 10 SDK (or in Docker, see `vr_app/README.md`):

```bash
cd vr_app/Core.Tests
dotnet format --verify-no-changes
dotnet test
```

And the Unity tests, with Unity 6000.3.31f1 installed and the project closed in Unity, from the repo root (each exits with 0 when every test passes):

```bash
UNITY=/Applications/Unity/Hub/Editor/6000.3.31f1/Unity.app/Contents/MacOS/Unity
$UNITY -batchmode -projectPath vr_app -runTests -testPlatform EditMode -testResults /tmp/editmode.xml -logFile -
$UNITY -batchmode -projectPath vr_app -runTests -testPlatform PlayMode -testResults /tmp/playmode.xml -logFile -
```

Each folder's README lists the commands to run its checks locally.

To look for em dashes and en dashes before you push (no output means none found):

```bash
git grep -n -I -F --untracked -e $'\xe2\x80\x93' -e $'\xe2\x80\x94' -- . ':!*.lock' ':!*package-lock.json'
```

## Safety rules

These apply to every change. README.md has the full list.

- Flight commands only go to SITL, through the `sim_only` guard.
- Head tracking only moves the gimbal. It never controls flight.
- No secrets in the repo. Keep them in a local `.env` file (git ignores it) and commit a `.env.example` with placeholder values.

## Writing style

Docs, code comments, and commit messages are plain and direct. No em dashes or en dashes. No hype.
