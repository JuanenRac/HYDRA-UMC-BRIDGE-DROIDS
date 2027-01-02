# Changelog

All notable changes to this project are documented here.

## [Unreleased]

## [0.2.5] - The global stop is obeyed as shipped and no cell source means inhibited

- Documentation: the server now announces the global stop as it comes (`HYDRA_UMC_SAFETY_PUBLISH_STOP=0` turns that off), while its MQTT bridge is on (off by default).
- **Obeying the global stop is now the factory setting:** the bridge follows the announcement of the server without being asked; `HYDRA_UMC_DROIDS_GLOBAL_STOP` set to `0`, `false`, `no` or `off` switches it off. An announced stop refuses new jobs and does not cut the Spot session: `cut_on_global_stop` is now `false` as it comes (it was `true`). With `true` the stop also ends the software e-stop, and a standing robot can lose its motors and fall. Where no stop is announced nothing is refused (unless the strict switch is on); a warning in the log says the state of the stop is unknown. With the access list of the broker on, allow the user of the bridge to subscribe to `hydra/swarm/safety/estop`. Not tried with a real robot.
- **A hold that reaches nothing says so:** `cmd/hold`, `cmd/stop` and an accepted ABORT answer that nothing was sent to the robot and point to `cmd/estop`; before, they read as a hold that had been asked. `HYDRA_UMC_DROIDS_STOP_ACTION=estop` makes `cmd/stop` cut the robot (off by default); `cmd/pause` and `cmd/resume` are refused.
- **Change of behaviour: no source of the cell state means INHIBITED**, not READY. `policy.ready_without_cell_source = true` keeps the old behaviour.
- **A configuration file that does not exist is an error** when a path was given, and a warning for the default one.
- **The robot session is closed when the service stops** (SIGTERM included): motors off, lease given back. Tested with a fake session, never with a robot.
- `policy.state_file` keeps the idempotency keys across restarts (empty by default).
- **A stop that arrives late still stops:** with signed commands on, an ABORT whose signature is good is acted on even after it has expired, and each one is logged as a warning that starts with `AUDIT`; any other expired job and a bad signature are refused as before. This comes with the SDK release 0.8.0.4: every reference to HYDRA-UMC-SDK in this repository names the tag v0.8.0.4. Tested with fakes, never with a machine.
- **The signed commands switch is obeyed:** with `HYDRA_UMC_DROIDS_SIGNED_COMMANDS=yes` every `cmd/job` must be signed with the key in `HYDRA_UMC_DROIDS_COMMAND_KEY_FILE`, and without a usable key the bridge does not start. Before, the switch was accepted and unsigned jobs still ran. It stays off by default.
- Repository structure: the number of automated tests shown in the tree and in the picture is the current one (366).
- READMEs: the number of automated tests is the one of the last run on GitHub (366).

## [0.2.4] - A failed emergency cut is reported and tried again

### Fixed

- **An emergency cut that fails is no longer answered as executed:** `cmd/estop` says `executed: false` with the error, and the cut is tried again on every new request and on every round of the session until it works.

- READMEs: the safety note says which real machines motion commands have moved (a 3D printer and a pick and place machine, not a CNC or a laser).

### Added

- Deterministic tests of the limits and failures of the waypoint walk and of the pick and place: timeouts and reaches that are boolean, NaN, infinite, zero, negative or too large for a float, the inclusive reach limit, blank or non-text names and object ids, a clock that goes backwards, and sinks that fail. Tests with doubles; not run on a robot.

### Changed

- The README files in the eight languages state the current number of automated tests, 362.
- The SDK is pinned to its release 0.8.0.2: every reference to HYDRA-UMC-SDK in this repository names the tag v0.8.0.2.
- The copy of the document policy takes the canonical text of the SDK: a `package.json` that does not hold what is expected is refused with a message instead of raising.
- The lock of the shared tools records the current text of the shared files.
- The lock of the shared tools records the current text of `tools/status_lights.py` and `tools/universal_readme_check.py`.
- The name and e-mail of the author are now in the file headers.

## [0.2.3] - Pinned to SDK 0.8.0.1 and shared tooling refresh

- **The SDK is pinned to its release 0.8.0.1:** every reference to HYDRA-UMC-SDK in this repository (dependency pins, workflow downloads and the lock file where there is one) names the tag v0.8.0.1.
- **The shared project tool is refreshed:** `doctor` counts a CHANGELOG note written right under the version heading, and the ecosystem release check reports a clear problem when `repositories` is not a list.
- **The README is regenerated from its source:** the iOS app is listed as SwiftUI in the related repositories, in the eight languages.

- **The shared tool lock no longer names the removed workflow:** `tools/shared_tools.lock.json` drops `dashboard-dispatch.yml`, which is not part of the repository any more.

- **No workflow runs on a timer any more:** the scheduled triggers (and the notice sent to the central dashboard, where there was one) are removed, so GitHub Actions only works on the software of this repository when it changes or when a person starts it.

## [0.2.2] - Hardening and fixes

- **The SDK is pinned to its release 0.8.0.0:** every reference to HYDRA-UMC-SDK in this repository (dependency and workflows) names that tag.

- **The droid no longer walks home while the cell is not ready:** `policy.return_home_always` is now `false` by default (in the code and in `config/bridge.json`), so `COMPLETE` -> `RETURN_HOME` needs a `READY` cell and an `IDLE` or `READY` droid like every other movement. Set it to `true` to forward the way home whatever they report, as before. Tests with doubles; not run on a robot.

- **The settings announced by the server can no longer switch a protection off:** `globalStop` and `cutOnGlobalStop` set to `false` are ignored and said in the log, like `confirmationRequired: false` and `returnHomeAlways: true` already were. Switching a protection off needs the configuration of the host and a restart.

- **A number too large for a float is refused instead of failing with an overflow:** every check of a finite number now goes through one helper, and a test keeps `math.isfinite` from being called anywhere else in the package.

- **The coverage floor of the tests follows the measured value:** it goes from 92 to 95 percent, so a drop in the coverage of the tests is caught by the CI.

## [0.2.2]

- Successful incremental build: synchronized package metadata and `hydra-umc.project.json`.

## [0.2.1] - A Spot state that does not say whether it moves is no longer read as

- **A Spot state that does not say whether it moves is no longer read as free:** `unknown_motion_is_idle` is now `false` by default (in the code and in `config/spot_session.json`), so a `RobotState` with neither posture nor velocity is not trusted. A configuration that sets it to `true` keeps the old reading.

- **Token and password files saved with a byte order mark are read:** a file written by an editor of Windows as "UTF-8 with BOM" kept the mark in front of the secret, so the credential was refused or could not be sent in a header. The mark is dropped now; a file in another encoding (UTF-16) is refused with a clear message.

## [0.2.0] - Signed global stop release and settings that survive a restart

- **The switches announced by the server survive a restart:** the counter of the last signed settings message and the values it carried are kept in a state file (`HYDRA_UMC_DROIDS_SETTINGS_STATE_FILE`, or the settings key file with `.state.json` after its name), so a restart neither forgets the replay counter nor comes back less strict: following the global stop, cutting the session on it, requiring the confirmation and the restriction on going home are applied again at the start; anything that relaxes the bridge needs a current signed message. A message that arrives expired is now said in the log.
- **The state of the cell can come from a real source:** `HYDRA_UMC_DROIDS_CELL_STATE_SOURCE` (`fixed`, `file` or `safety_zones`, the shared readers of the SDK) is what the gate reads besides the Spot session, and the answer to a job names it in `cell_source` (`none` without one, where the cell is `READY` as before). Whatever cannot be trusted reads as `SAFE_STOP`. Tests.
- **The SDK is pinned to its 0.7.6 release:** the dependency line of `pyproject.toml` and the workflows name the tag `v0.7.6` instead of a commit. With a key file for the global stop, the shared guard of that release keeps the newest signed announcement it accepted on disk across restarts.
- **The signed release of the global stop is remembered across restarts:** with `HYDRA_UMC_DROIDS_GLOBAL_STOP_KEY_FILE`, the bridge keeps on disk the newest signed announcement it accepted and the `READY` in force, so an old signed `READY` published again after a restart ends nothing. A file that is damaged, altered or made for another key or topic keeps the bridge still until an operator removes it and restarts; when it cannot be written a `READY` is not believed; a bridge that was stopped starts stopped. Without the variable the file is in `$STATE_DIRECTORY` (systemd), else in `$XDG_STATE_HOME/hydra-umc` or `~/.local/state/hydra-umc`; in a container keep it on a volume. `HYDRA_UMC_DROIDS_GLOBAL_STOP_STATE_FILE` names the file. The SDK pin moves to the commit that carries it.
- **Only a signed release ends the global stop, when asked:** with `HYDRA_UMC_DROIDS_GLOBAL_STOP_KEY_FILE` every `SAFE_STOP` is obeyed as before and a `READY` counts only when the server signed it with that key. Off without a key file. It needs the SDK version that carries the signed announcement.

## [0.1.9]

- **The status table of the README shows the exact test count as confirmed:** the table is regenerated from the recorded data, so the Tests line is green for a count that was collected and that a workflow runs. The README and its seven translations are regenerated.

- **The README names the session settings of the observed state:** the configuration table lists `cut_on_broker_loss_s`, `moving_speed_mps`, `unknown_motion_is_idle` and the fixed frame of a forbidden zone, the test table lists the fixture and walk-limit tests, and the test counts are current. The README and its seven translations are regenerated.

- **A forbidden zone can be given in a fixed frame:** `ForbiddenZone` takes `frame` (`body` by default, as before, or `odom`); a walk is then judged from the pose of the robot (`pose_in_odom` of `walk_to`), so the same zone gives the same answer whatever way the robot faces, and a walk with such a zone and no pose is refused.

- **The observed state of the robot reads its velocity and every e-stop of the state:** a body that moves faster than `moving_speed_mps` is RUNNING even when the posture does not say so, an e-stop reported as engaged is STOPPED, and with `unknown_motion_is_idle` set to false a state that carries neither posture nor velocity is not trusted (the default keeps the old reading). The check-in of the e-stop now empties the queue of the keep-alive and fails only when an item is an error. The tests read fixtures shaped like the state message of the robot.

- **The session can cut the robot when the broker has been lost for too long:** `cut_on_broker_loss_s` (0 by default, which changes nothing) cuts the e-stop endpoint once the connection to the broker has been down for longer than that many seconds, because the bridge no longer hears the stop commands then. A short network drop does not cut anything unless the value is set below its length.

- Successful incremental build: synchronized package metadata and `hydra-umc.project.json`.

## [0.1.8]

- **The retained state is published at every cut, not only when a status or an e-stop command is handled:** the session tells the bridge the reason of each cut (an operator request, the global stop, a lost lease or link) and the bridge publishes `state` on the broker at that moment; the keep-alive thread also publishes it when the session, the reason of the cut or the link changed since the last publication (and the first time after a connect), and a publication that fails is tried again at the next tick. The safety zones service reads this topic to hold new starts of the cell while a droid is cut. Tested with a list as the publisher (a cut from outside, the global stop, the command over MQTT, no connection, a publisher that fails, a hook that raises); not tried against a broker or a robot.

- **The SDK pin and the shared tools are up to date:** the SDK dependency names the newest release tag, and the shared tools are the canonical copies again.
- **A job whose first attempt left no answer can be looked up instead of refused, off by default:** with `HYDRA_UMC_DROIDS_IN_DOUBT_CONSULT=1` (or `in_doubt_consult=True` on `DroidCoordinator`) a repeated idempotency key that was claimed but never answered is answered with the state the droid reported with the repeat ("the droid now reports ..."). The action is never sent again, the reading is stored so a further repeat gets the same answer, and a repeat that comes with no reported state leaves the repeat refused. An action that only reduces risk (hold position, go home) is still forwarded again, as before. Without the switch the repeat is refused exactly as before. Tested with a scripted state (`tests/test_in_doubt_consult.py`, simulation only).

- **The SDK pin moves from v0.5.9 to v0.6.4:** `pyproject.toml` and the workflows that check the SDK out (`ci.yml`, `simulation.yml`) name the same release, so the contract fixtures and the client the tests run against are the ones the SDK publishes today (job intake with its in-doubt policy, the CAN OTA progress contract, the release digest and the pin checker). `tools/bump_version.py` takes the shared copy with a single entry point. No bridge behaviour changes; the existing tests pass unchanged against the new release.
- **More tests of the human confirmation and a fault-scenario bench of the Spot session:** every claim of the confirmation token that is missing, mistyped or out of range, the clock limits at the exact second, the single use under racing threads and the bounded memory of used tokens (`tests/test_human_confirmation_edges.py`); a robot that loses its e-stop, its lease or its link, a battery that sinks, a state that goes stale and a seeded storm of faults over four hundred keep-alive rounds (`tests/test_session_fault_scenarios.py`). Both run in the simulation bench, and CI now measures coverage with a floor.
- **A platform profile can limit the speed and forbid zones, not only the distance of a walk:** `PlatformProfile.max_speed_mps` is applied to the walk command as a velocity cap (`bosdyn_speed_params`, a walk that has to be limited and cannot be is refused, never sent unlimited) and `PlatformProfile.forbidden_zones` (rectangles in the frame of the goal) refuse a walk that ends in a zone or crosses one on its straight path. `profile.walk_limits()` gives the three arguments of `walk_to`; both limits are off in the built-in profiles, and a profile with a speed that is not a finite positive number cannot be built. The cap follows the documented Spot SDK shape and has not run against a real Spot. `tests/test_walk_limits.py` (17 tests).
- **Going home is refused while the robot reports a fault:** `RETURN_HOME` stays an always-forwarded de-escalation in every other state, but a robot whose observed state is `FAULT` is not told to walk; the answer carries the code `RETURN_HOME_ROBOT_FAULT` and a clear reason, and holding position stays available. 2 tests.
- **The policy switches can be set from Server Admin, in the tightening direction only:** `confirmationRequired` can require the human confirmation and `returnHomeAlways` set to false puts going home back through the gate; a value that would relax the host's own configuration is ignored. They arrive in the signed settings message like `globalStop` and `cutOnGlobalStop` (same host switch, same key). 3 tests.
- **Going home is a de-escalation that is always forwarded:** a droid that has just placed an object still reports `RUNNING`, so the way home stayed blocked until it reported `IDLE`. `RETURN_HOME` (with `HOLD_POSITION`) now goes through whatever the cell and the machine report, the same rule BRIDGE-UAV applies to return to launch, land and disarm, and a repeat of that job is forwarded again. It is still refused while the global stop of the server is on. `policy.return_home_always` in `config/bridge.json` (true by default) puts it back through the gate.
- **A human confirmation signed by the server, valid once, is required for the jobs that move the droid, on by default:** a job that walks, picks or places carries `operator_confirmation`, a short HS256 token for that action and job (`policy` in `config/bridge.json`, key read from a file, lifetime limit, replay refused); a job refused for another reason does not use the token up and keeps its idempotency key free. Holding position and going home never need it. Pure standard library.
- 19 new tests (simulator evidence only; no droid was involved).

- Successful incremental build: synchronized package metadata and `hydra-umc.project.json`.

## [0.1.7] - Link watchdog, GraphNav scenarios and a coverage floor

- **README: the platform statement:** a note says that where the README speaks of the CM5 it means the pilot bench that runs today, and that the target platform of HYDRA-UMC, an NVIDIA Jetson Orin NX 16 GB, is a design that has not been built or tested.
- **The tests have a coverage floor of 92 %:** `tools/coverage_floor.json` holds the measured line and branch coverage of the bridge, rounded down (92.3 % measured in the CI environment), and `python tools/hydra_project_tool.py coverage` warns when it falls below it (a warning, not a CI check). Tooling only: no behaviour changes.
- **The real-session factory and the keep-alive loop are tested without a Spot:** `tests/test_open_bosdyn_session.py` (14 tests) replaces the vendor library with a small fake and checks that `open_bosdyn_session` authenticates, synchronises the clock, registers the e-stop endpoint with the configured timeout, takes and gives back the lease, powers on and off with the timeouts and reads the robot state as plain data, that a missing library is a clear error, and that `run_forever` ticks a ready session, leaves a session that is not ready alone and always closes its dispatcher. Line coverage of the bridge goes from 86 % to 93 % (`spot_session.py` 75 % to 94 %, `mqtt_transport.py` 85 % to 96 %).

- **A watchdog for the link to the robot:** the session counts how long the robot has gone without answering a state reading (`link_silent_s`, `link_lost` once it passes `max_link_loss_s`, 10 s by default) and the retained state reports both. A switch, `cut_on_link_loss` (off by default, in `config/spot_session.json`), makes the keep-alive cut the session when the link is lost, so the state reads SAFE_STOP; with it off the watchdog only reports. A reading that is not a mapping counts as silence and an answer resets the count. 8 more tests with the Spot emulator; not run against a real Spot.
- **GraphNav and arm scenarios against the emulated robot:** `tests/spot_map_arm_emulator.py` adds a map with named waypoints and a gripper that follow the posture, the motor power and the emergency stop of the emulated Spot, and `tests/test_spot_map_arm_emulated.py` runs the walk to a waypoint (reached, stuck, lost), the cut of a walk by the emergency stop and by a global stop, and pick and place with a grasp that is refused, dropped or out of reach. Simulator evidence only; nothing here has run against a real Spot.
- **A visible simulation bench:** the workflow "Simulation bench" runs the emulators and fakes of the bridge without hardware on every push, by hand and once a week; `docs/SIMULATION.md` says what it exercises and what it cannot show.

## [0.1.6] - The bridge starts as a service: python -m hydraumcbridgedroids reads config/bridge.json (broker, client id, connection retries and, optionally, the Spot to open) and config/spotsession.json, brings up the Spot session when a... (and 11 more changes)

- **The bridge starts as a service:** `python -m hydra_umc_bridge_droids` reads `config/bridge.json` (broker, client id, connection retries and, optionally, the Spot to open) and `config/spot_session.json`, brings up the Spot session when a Spot is named (the service stops with a non-zero status if the bring-up fails, so the service manager restarts it) and serves the MQTT topics. The passwords are read from the files the configuration names, never from the configuration itself or the command line. Without a Spot the bridge only gates jobs. `--check` validates the configuration and opens nothing; a mistyped key or a value of the wrong type is an error. 9 more tests. Not run against a real broker or a real Spot.

- **The build test of the repository compiles only on CI or when allowed:** for the stacks that compile (`rust`, `go`, `android`, `flutter`, `firmware-c`), `tools/build_test.py` prints `BUILD_TEST=SKIPPED` with exit status 2 on a plain PC, never a pass; `ALLOW_LOCAL_BUILD=1` allows it and a CI runner always may. The `python` and `node` stacks are not locked.

- **The switches of Server Admin reach the bridge:** the bridge listens to the retained topic `hydra/bridges/droids/settings` and applies `globalStop` (the same as `HYDRA_UMC_DROIDS_GLOBAL_STOP`) and `cutOnGlobalStop` (the same as `cut_on_global_stop` of the session configuration) without a restart. It listens only when the host of the bridge allows it with `HYDRA_UMC_DROIDS_REMOTE_SETTINGS=1` (off by default); otherwise the topic is not even subscribed and the environment and the file keep deciding. A message that is too large, unreadable, of another schema or with a value of the wrong type changes nothing. 10 more tests.
- **The settings of the server are signed:** the retained settings message (schema 2) carries a counter (`seq`), `issued_at_ms`, `expires_in_ms` and an HMAC-SHA256 `signature` of the shared signed-command format of the SDK, made with the key of the server for this bridge. The bridge keeps that key in the file named by `HYDRA_UMC_DROIDS_SETTINGS_KEY_FILE` and follows the topic only when the host allows remote settings AND the key is usable; even with `HYDRA_UMC_DROIDS_REMOTE_SETTINGS=1` an unsigned message (or one of the old unsigned format), one signed with another key, altered afterwards, expired, issued in the future, asking too long a life, or older than the last one applied (a replay) changes nothing. 9 more tests.
- **The droid bridge speaks MQTT:** `mqtt_transport.py` routes `cmd/status`, `cmd/job` (the shared intake and the gate answer; nothing is sent to the robot), `cmd/hold` (never gated) and `cmd/estop` (cuts the Spot session) under `hydra/bridges/droids/`, keeps a retained `state` and an `availability` topic with a Last Will, and checks the session in on a timer. A retained message is never taken for a request.
- **The global stop cuts the robot:** when the switch of the global stop is on (`HYDRA_UMC_DROIDS_GLOBAL_STOP=1`, off by default) and the server announces `SAFE_STOP`, jobs are refused (an abort is let through) and, unless `cut_on_global_stop` is false in `config/spot_session.json`, the Spot session is cut at once, so the keep-alive of the software e-stop ends. `READY` does not bring the robot back: the operator starts a new bring-up. `tick_interval_s` (also in the file) sets the keep-alive period.
- 14 more tests of the routing, the intake and the cut.
- **The bring-up of a Spot, in software:** `spot_session.py` does the sequence a real Spot needs before it can be commanded (register the software e-stop, take the lease, optionally power the motors), checks the e-stop and the lease in on every tick, and cuts the robot when a check-in is refused or the lease is lost. Every step fails closed. The motors are not powered on unless the configuration asks for it. Its values (timeouts, battery floor, age of a reading, power on after bring-up, home waypoint) are read from `config/spot_session.json`; an unknown key or an out-of-range value is an error, not a silent default.
- **The state the gate reads comes from the robot:** `SpotSession.observed_machine_state()` turns the reading of the robot into the machine state the gate needs (e-stopped, faulted, motors off, low battery, walking, idle) and returns nothing when the reading is old, so a stale reading is never trusted.
- **Named waypoints of the recorded map:** `spot_graphnav.py` sends WALK_TO to a waypoint by name and RETURN_HOME to the configured home waypoint; an unknown name sends nothing and every navigation command expires by itself.
- **Pick and place with the arm:** `spot_manipulation.py` sends PICK_OBJECT only for an object the vision node reports and PLACE_OBJECT only with something in the gripper and inside the reach limit.
- 39 tests with the Spot emulator and fakes. None of it has run against a real robot; `docs/BENCH_TESTS.md` lists the steps for the bench.

## [0.1.5] - The droid bridge ships a bench script that lists the steps and expected results of the tests that need a real robot, all marked as not executed

- **A script for the bench:** `docs/BENCH_TESTS.md` lists the steps, the setup and the expected result of the tests that need a real robot; every step is marked as not executed.

## [0.1.4] - A message entry point with the shared intake and the universal README

- **A message entry point with the shared intake:** `DroidCoordinator.handle_message()` takes a job as it arrives from a transport and applies the SDK's `JobIntake`: a retained message is ignored, a malformed one is refused (no exception) and a repeated idempotency key is not run a second time; the answer given is stored with the key (`DroidCoordinator(IdempotencyStore(path))` keeps the keys across a restart, the default keeps them in memory). A repeated ABORT (hold position) is still forwarded, since repeating it is harmless. 7 tests.
- **README in the universal layout:** the README and its seven translations follow the layout that the four families share (22 sections in a fixed order), with an architecture picture and a repository-structure picture drawn from `docs/architecture.json` and `docs/structure.json`; the CI validator checks both pictures and the file tree. Where the repository has a service or an MQTT transport, the README now says how to start it and which environment variables it reads.

- **The layout of the README is checked in the CI:** the validator runs `tools/universal_readme_check.py` and lists, as a warning, what differs from the universal layout of the README.

## [0.1.3] - **The phase table, the required parameters and the gate are the shared

- **The phase table, the required parameters and the gate are the shared phase coordinator of the SDK** (`hydra_umc_sdk.phase_coordinator`), the same one the UAV and AMR bridges use. The actions, the order of the vocabulary and the answers are unchanged.
- Building no longer changes the version; raising it is the explicit `bump` command (`python tools/hydra_project_tool.py bump`). The build scripts only report the version they built, and CI fails if a build script runs a bump.
- The banner follows the animated style of the ecosystem banners, with the name, the kind and the technologies of the project.
- Added `tools/hydra_project_tool.py`: the same `validate`, `test`, `version`, `status` and `bump` commands in every repository. The checks run with `HYDRA_UMC_CI=1` and fail if the version changes; only `bump` changes it.
- The SDK is now fetched at a release tag instead of the main branch, so a change of the SDK cannot break this repository by itself.
- The SDK is pinned to 0.3.6, whose gate refuses a productive job when the bridge did not read the state of its machine. `DroidCoordinator.dispatch()` must be given the state the droid reported; without it the job is refused, and the claim written in the job message is no longer trusted. The tests now pass the observed state explicitly and check the refusal when there is none.
- Successful incremental build: synchronized package metadata and `hydra-umc.project.json`.

## [0.1.2]

- Successful incremental build: synchronized package metadata and `hydra-umc.project.json`.
- The licence is written as GPL-3.0-or-later in every header and in the package metadata.

## [0.1.1] - Maturity lowered to functional

- Maturity is functional: the code, tests and documentation are in place, but nothing here has been verified on real hardware yet, so the manifest no longer claims the established level.

## [0.1.0] - A stop that reaches the robot, goals that are the ones validated and a walk that expires

- **`HOLD_POSITION` has a transport.** `SpotDroidControl.hold_position()` sends bosdyn's `stop_command()` and is never gated. Before, `ABORT` mapped to `HOLD_POSITION` and the dispatch was accepted, but no method sent it, so a walking robot kept going to its goal.
- **`walk_to()` sends what the gate validated.** A `DroidDispatch` now carries the parameters it validated (`x` / `y` as finite floats, `object_id`) and `walk_to()` reads the goal from there instead of taking `goal_x` / `goal_y` next to it: the signature changes to `walk_to(builder, sink, dispatch, *, frame_tree_snapshot, command_timeout_s, goal_heading=0.0, max_distance_m=None)`. It refuses a dispatch that is not a `WALK_TO` (an accepted `PICK_OBJECT` used to be enough to walk), a goal or heading that is not finite, and a goal beyond `max_distance_m` (`PlatformProfile.max_walk_distance_m` is the profile's limit, none by default).
- **The walk expires.** `command_timeout_s` is required and becomes the command's `end_time_secs`, so the robot drops a walk that outlived this process instead of continuing to the goal unsupervised.
- **`sit()` stops the robot first** (`stop_first=True`, on by default) instead of sitting it down mid-stride, and does not sit a robot it could not stop. It still does not know where the robot stands.
- **`stand_request()`** takes its decision from `evaluate_job()` itself instead of repeating the rule, so it cannot drift from the SDK.
- **Refused commands are not "sent".** The real client returns a command id and raises for a command the robot cannot run; the test emulator now does the same (its refusals used to be a status in a returned object, and a test asserted `sent` for a command the robot had refused), and a response object whose `status` is not OK is not reported as sent.
- **Documentation.** The README and the guide no longer say the transport is missing, mention Bluetooth, or draw a path to the server that does not exist; they say what is missing before a real Spot can be commanded; `LICENSE` carries the full GPL-3.0-or-later text and the test counts are corrected.
- Not run against a real Spot or the vendor's simulator. The lease, the software E-Stop endpoint with its keep-alive and the motor power-on are not implemented, so this cannot command a real Spot yet; `RETURN_HOME`, `PICK_OBJECT` and `PLACE_OBJECT` have no transport.
- 14 new tests (57 in total); an unused import in the CI validator removed.

## [0.0.9] - The gate can use the machine state the droid reports

- **Observed machine state.** `DroidCoordinator.dispatch()` takes the state the droid reported as an optional argument; when it is given it replaces the `machine_state` a requester wrote in the job (a message anybody on the broker may publish) in the shared gate. Without it the claim is still used. `stand_request()` already took the machine state explicitly.
- Four new tests (tests/test_observed_state.py).

## [0.0.8] - Platform capability profiles and a simulated droid

- **Platform capability profiles and a simulated droid** (`platform_profiles.py`):
  `MOBILE_ONLY` and `MOBILE_MANIPULATOR` state the minimum a platform must
  support for an action trigger to be forwarded to it. `check_against_profile()`
  refuses an action outside the profile (for example pick/place on a
  mobile-only platform) instead of sending it to hardware without that
  capability; `HOLD_POSITION` is never blocked. `SimulatedDroid` records
  what a profile accepts with pure bookkeeping - it imports no transport
  and cannot produce real motion. Eight new tests (39 in total).

## [0.0.7] - spot_transport.py now catches real bosdyn-client failures, not just OSError

- **`spot_transport.py`'s `_send()` now catches real bosdyn-client
  failures, not just `OSError`** - a real bosdyn-client failure (expired
  auth token, RPC timeout, a real robot fault) raises from bosdyn's own
  exception hierarchy (`bosdyn.client.exceptions.Error`), not `OSError`
  - it used to propagate uncaught instead of degrading to a clean
  `SpotSendResult(False, ...)` like this bridge's other transports
  already do. The real exception class is imported lazily (same
  reasoning as `open_bosdyn_robot_command()`) and narrowly matched - a
  genuine bug in this module's own code still surfaces as an unhandled
  exception rather than being silently downgraded. New regression tests
  prove both paths: a real bosdyn error degrading cleanly (a fake
  `bosdyn.client.exceptions` module is injected into `sys.modules` to
  exercise the real import-and-isinstance-check code without needing the
  real SDK installed) and an unrelated bug still propagating.
- **`hydra-umc.project.json`** - `maturity` raised from `functional` to
  `established`, matching the real substance already shipped in 0.0.4
  (real, gated coordination logic plus a real bosdyn-client Spot command
  sender, lazily imported, same rigor and scope as sibling bridges
  already marked `established` - e.g. HYDRA-UMC-BRIDGE-CNC). Metadata-only,
  no code change, no version bump.

## [0.0.6] - A bosdyn-client-shaped Spot emulator, not a record-only fake sink

Until now the only doubles here were `FakeBuilder` (opaque sentinels) and
`FakeSink` (records one call, or raises). A real Spot's
`RobotCommandClient.robot_command()` accepts a real `RobotCommand`
protobuf whose `synchronized_command.mobility_command` carries exactly
one of a `stand_request` / `sit_request` / `se2_trajectory_request`;
returns a `RobotCommandResponse` with an integer `command_id` and a
`status` from the real `RobotCommandResponse.Status` enum (`STATUS_OK`,
`STATUS_NOT_POWERED_ON`, `STATUS_EXPIRED`, `STATUS_TOO_DISTANT`,
`STATUS_BEHAVIOR_FAULT`, ...), NOT an exception for a command the robot
simply cannot execute - only for a real RPC / lease failure; and moves
the robot through a real posture/motion state machine a caller polls with
`robot_command_feedback(command_id)`.

New `tests/spot_emulator.py`: `SpotCommandBuilderEmulator` builds
real-proto-shaped command objects; `SpotRobotEmulator` (the sink)
executes them against that state machine (POWERED_OFF / SITTING /
STANDING / MOVING), rejecting a trajectory from a sit with
`STATUS_BEHAVIOR_FAULT`, one past the ~50 m body-frame limit with
`STATUS_TOO_DISTANT`, one with an `end_time_secs` in the past with
`STATUS_EXPIRED`, and every motion command while E-stopped with
`STATUS_NOT_POWERED_ON`. `engage_estop()` / `set_lease_held()` /
`power_off()` / `raise_behavior_fault()` drive the physical side; a lease
lost mid-RPC is raised as `OSError` so `SpotDroidControl._send()`
degrades it cleanly. New `tests/test_spot_emulator.py` runs this
bridge's real `SpotDroidControl` end to end against it (9 tests): the
full stand -> walk -> arrive (via feedback) -> sit lifecycle over real
proto commands, and each real refusal path. 31 tests total.

## [0.0.5] - The SDK's own real phase-construction rejection reached this bridge's test suite

A second, closer review found this bridge's own
`test_unknown_sdk_phase_fails_closed_instead_of_guessing_an_action` still
constructed a `BridgeJob` directly with a raw `"SOME_FUTURE_PHASE"`
string - HYDRA-UMC-SDK's own real fix now rejects that AT
CONSTRUCTION TIME, so the test never even reached the coordinator's own
assertion. Split in two, same as HYDRA-UMC-BRIDGE-UAV's own
already-updated test: a new
`test_constructing_a_bridge_job_with_an_unknown_phase_is_refused_by_the_sdk_itself`
proves the SDK's own real rejection, and the original test now uses a
minimal explicit double (`SimpleNamespace(phase=...)`) to keep proving
`DroidCoordinator.dispatch()`'s own defensive `_phase_actions.get(...)`
fallback still fails closed - real defense-in-depth, not weakened to let
the old construction succeed again.

## [0.0.4] - Real bosdyn-client Spot command transport (pre-real: connected, not simulated)

- **`spot_transport.py`** (new) - this bridge's first real transport:
  `SpotDroidControl` builds and sends real Boston Dynamics bosdyn-client
  commands for an already-gated dispatch, using the real, documented API
  ([dev.bostondynamics.com/python/bosdyn-client](https://dev.bostondynamics.com/python/bosdyn-client/src/bosdyn/client/robot_command)):
  `sit()` -> `RobotCommandBuilder.synchro_sit_command()` (always allowed,
  same reasoning as `DroidCoordinator.sit_request()`); `stand()` ->
  `RobotCommandBuilder.synchro_stand_command()`, gated through
  `DroidCoordinator.stand_request()`'s own READY+IDLE check rather than
  re-implementing it; `walk_to()` ->
  `RobotCommandBuilder.synchro_trajectory_command_in_body_frame(...)`,
  gated on an already-accepted `DroidDispatch`. All three send through
  `RobotCommandClient.robot_command()`. Both the command builder and the
  command sink are written against small Protocols matching bosdyn-client's
  own real method signatures, so the gating/composition logic is
  unit-testable with plain fakes - no real Spot, network, or bosdyn-client
  install required. `open_bosdyn_robot_command()` is the one place
  `bosdyn-client` (new optional `[spot]` extra) is imported, lazily,
  following its own documented bring-up sequence (create SDK, create robot,
  authenticate, wait for time sync, get the command client), degrading to a
  clear `RuntimeError` instead of a bare `ImportError` when it isn't
  installed.
- 6 new regression tests against fake builder/sink objects - 19/19 tests
  passing.

## [0.0.3] - Real STAND/SIT posture commands

- **`coordinator.py`** - added `STAND`/`SIT`, real posture primitives this
  coordinator never modeled at all before. Researched against Boston
  Dynamics' real, public
  [Spot SDK `basic_command.proto`](https://github.com/boston-dynamics/spot-sdk/blob/master/protos/bosdyn/api/basic_command.proto):
  its own foundational mobility commands are `stand`/`sit`/`selfright`/
  `safe_power_off`, not just walk/manipulate - a real, near-universal
  legged-robot vocabulary this bridge's own `WALK_TO`/`PICK_OBJECT`-only
  set was missing entirely.
- `sit_request()`/`stand_request()` (new) expose them as standalone
  requests, deliberately outside the `JobPhase`-driven `dispatch()` flow
  (no phase naturally means "stand up" or "sit down"). `sit_request()`
  is always accepted - a real de-escalation into a safe, stable resting
  posture, same reasoning as `HOLD_POSITION`. `stand_request()` requires
  a `READY` cell and `IDLE` machine - a real productive-readiness
  transition, gated the same way every other productive action here is.
- `action_plan()`'s static schema bumped `1.0` -> `1.1` (now includes
  `STAND`/`SIT`).
- 3 new regression tests - 13/13 tests (3 subtests) passing.

## [0.0.2] - Finite-coordinate and non-empty-identifier gate

- Required finite numeric coordinates for `WALK_TO` and `PLACE_OBJECT`, and a
  non-empty identifier for `PICK_OBJECT`, before any future droid transport.
- 10/10 tests passing.

## [0.0.1]

- Added a dependency-free droid coordination core (`DroidCoordinator`):
  a real, named action-trigger vocabulary (`WALK_TO`/`PICK_OBJECT`/
  `PLACE_OBJECT`/`RETURN_HOME`/`HOLD_POSITION`), each with its own real
  required-parameter contract validated before a job ever reaches the
  shared `HYDRA-UMC-SDK` safety gate.
- Added non-mutating build-test scripts and CI SDK checkout, matching
  the rest of the External Automation / Mobile Bridges family.
- Standardized README in all 7 ecosystem languages (English, Spanish,
  French, Italian, German, Simplified Chinese, Japanese), project banner
  and manifest to match the ecosystem's established-project structure.
- No real Wi-Fi/BT/4G-5G transport adapter or physical droid validated
  yet - this is a plan-only coordination boundary.
