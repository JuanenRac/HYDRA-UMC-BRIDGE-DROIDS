<!-- =============================================================================
HYDRA-UMC-BRIDGE-DROIDS - Technical bridge guide
Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
GPL-3.0-or-later - see LICENSE
============================================================================= -->

# HYDRA-UMC-BRIDGE-DROIDS Technical Guide

## Scope and operating model

This bridge maps a validated `BridgeJob` to a **static droid action plan**. The current core has no transport dependency (no Wi-Fi/Bluetooth/cellular socket, no vendor SDK), so it can be verified on Windows, Linux or CI without a real droid. `DroidCoordinator.dispatch()` emits only a named action trigger from a `BridgeJob`'s phase - `WALK_TO`, `PICK_OBJECT`, `PLACE_OBJECT`, `RETURN_HOME` or `HOLD_POSITION` - plus whether the job's own real parameters satisfy that action's minimum contract, never a joint command, gait pattern or balance instruction. `STAND`/`SIT` are the same real trigger vocabulary but reached through separate, standalone `stand_request()`/`sit_request()` calls rather than `dispatch()`, since no `JobPhase` naturally means "stand up" or "sit down" - see `spot_transport.py` below for how they reach a real droid.

`PREPARE`/`PROCESS` map to `WALK_TO`, `LOAD` to `PICK_OBJECT`, `UNLOAD` to `PLACE_OBJECT`, `COMPLETE` to `RETURN_HOME`, and `ABORT` to `HOLD_POSITION` - the one action a droid should always be able to reach regardless of cell state; `SpotDroidControl.hold_position()` is its transport. `RETURN_HOME`, `PICK_OBJECT` and `PLACE_OBJECT` have no transport yet (they need the robot's navigation map and its manipulation API, and a real robot to prove them). `COMPLETE` -> `RETURN_HOME` is a walk across the floor, so by default it goes through the same gate as every other movement (cell `READY`, droid `IDLE` or `READY`); with the cell in `SAFE_STOP`, `INHIBITED` or `FAULT` the droid stays where it is. `policy.return_home_always` in `config/bridge.json` (`false` by default) set to `true` forwards it whatever the cell and the machine report, for a place where nobody can be in the way; a robot that reports `FAULT` is refused in both cases (code `RETURN_HOME_ROBOT_FAULT`), and so is any way home while the global stop of the server is on. The signed settings of Server Admin only tighten: they can switch the global stop and the cut on it on, require the confirmation and set `returnHomeAlways` to `false`; the opposite values are ignored and said in the log. A job that walks, picks or places must also carry `operator_confirmation`, a short token signed by the server for that action and that `job_id`, valid once (`policy.confirmation_required`, on by default; `human_confirmation.py`, `droid_policy.py`); holding position and going home never need it. An unknown SDK phase, or a job missing a required parameter for its own mapped action, is rejected before it is ever forwarded. `DroidCoordinator.dispatch()` itself is still `plan-only`, never a live command - only `spot_transport.py`'s `SpotDroidControl`, given an already-gated dispatch explicitly, ever reaches the network.

`spot_transport.py` is this bridge's first real transport, targeting Boston Dynamics Spot via bosdyn-client over IP (there is no Bluetooth transport): `sit()`/`stand()`/`walk_to()`/`hold_position()` build the real, documented `RobotCommandBuilder` command (`synchro_sit_command`/`synchro_stand_command`/`synchro_trajectory_command_in_body_frame`/`stop_command`) and send it through `RobotCommandClient.robot_command()`. `stand()` delegates its gate to `DroidCoordinator.stand_request()`, which takes its decision from the SDK's `evaluate_job()` itself - a single source of truth. `hold_position()` is never gated. `sit()` stops the robot first (`stop_first=True`), so it is not told to sit down mid-stride; it does not know where the robot stands (stairs, a doorway), which needs its robot state.

`walk_to()` sends what the gate validated: a `DroidDispatch` carries its validated `parameters` (`x` / `y` as finite floats, `object_id`), and `walk_to()` reads the goal from there, only for a `WALK_TO` dispatch - an accepted `PICK_OBJECT` is not a permit to walk. It also requires `command_timeout_s`, which becomes the command's `end_time_secs`: the robot drops a walk that outlived this process instead of continuing to the goal unsupervised. A goal farther than `max_distance_m` (a profile's `max_walk_distance_m`) is refused. The real `RobotCommandClient` returns a command id and raises for a command the robot cannot run; a response object whose `status` is not OK is not reported as sent either.

**What is missing before a real Spot can be commanded.** Registering a software E-Stop endpoint with its keep-alive (the dead-man that cuts the robot when this bridge dies), acquiring and keeping the lease, and powering the motors on are not implemented: `open_bosdyn_robot_command()` only authenticates and syncs time. Nothing in this repository has been run against a real Spot or the vendor's simulator. `walk_to()`'s `frame_tree_snapshot` is accepted as a caller-supplied opaque value sourced from the robot's own live state (via bosdyn-client's `RobotStateClient`) - this module forwards it, never computes or interprets it. `open_bosdyn_robot_command()` is the one place `bosdyn-client` (optional `[spot]` extra) is imported, lazily.

**Where the cell state comes from.** A cut Spot session is a faulted cell. For the rest the bridge reads the source named by `HYDRA_UMC_DROIDS_CELL_STATE_SOURCE`: `fixed` (the word of `..._VALUE`), `file` (`..._PATH`) or `safety_zones` (the signed verdict of the safety zones service, `..._PATH` or `..._URL` with `..._KEY_FILE`); whatever cannot be trusted reads as `SAFE_STOP`, and a source that cannot be built stops the start. Without a source the cell is `INHIBITED`; `policy.ready_without_cell_source = true` reads it as `READY`. The answer to a job names the source in `cell_source`.

**Stops over MQTT.** The service cannot make the robot hold: `cmd/hold`, `cmd/stop` and an accepted `ABORT` say that nothing was sent. `cmd/estop` cuts the robot; `HYDRA_UMC_DROIDS_STOP_ACTION=estop` makes `cmd/stop` (the name the server sends) do the same. `cmd/pause` and `cmd/resume` are refused. On shutdown (SIGTERM or Ctrl+C) the motors are powered off and the lease given back. `policy.state_file` keeps the idempotency keys across restarts.

With `HYDRA_UMC_DROIDS_REMOTE_SETTINGS` the server can tighten the switches; see `remote_settings.py` for the key it is signed with.

**Starting the service.** `python -m hydra_umc_bridge_droids` (or `--config FILE`, or `HYDRA_UMC_DROIDS_CONFIG`) reads `config/bridge.json`: the broker (`mqtt.host`, `port`, `client_id`, `username`, `password_file`, connection retries) and, optionally, the Spot to open (`spot.host`, `username`, `password_file`); the session values stay in `config/spot_session.json`. Passwords are read from the files named there, never from the configuration or the command line. With no `spot.host` the bridge only gates jobs and has nothing to cut; with one, the bring-up must succeed or the service exits non-zero so the service manager restarts it. `--check` validates the configuration and opens nothing; an unknown key or a value of the wrong type is an error. Not run against a real broker or a real Spot.

## Compatible platforms

The action-trigger boundary is for legged/humanoid droid platforms that retain their own onboard whole-body control authority. Boston Dynamics Spot (via bosdyn-client, above) is now a real, implemented transport. A generic transport for a different platform - typically an embedded compute module (Jetson-class or equivalent) running its own gait/balance stack and exposing a documented command interface over Wi-Fi, Bluetooth or a cellular (4G/5G) link - is still future work, introduced only after that platform is selected and tested. Sending a real command still requires a real, reachable Spot and valid credentials - this repository has not been exercised against either yet. The test emulator (`tests/spot_emulator.py`) answers like the real client (an id for an accepted command, an exception for a refused one) but is hand-written: a pass there is not a pass on a robot.

## Scripts and verification

| Script | Purpose | Changes version/CHANGELOG? |
|---|---|---|
| `build-test.bat` / `build-test.sh` | Compile Python and run local tests | No |
| `build.bat` / `build.sh` | Run the same validation, then build (never changes the version) | No |

Set `HYDRA_UMC_SDK_ROOT` when the SDK is not a sibling checkout. Use `build-test` during development; it is the only safe default before a real transport adapter exists.

## Adding a new script

Keep a new script in the repository root only when it is an operator entry point. Add the standard copyright header, state whether it mutates version/CHANGELOG, print numbered steps, and end `.bat` scripts with `pause`. Put reusable Python logic under `tools/`, compile it in `tools/build_test.py`, add deterministic tests and document the command in the README and this guide. A script must not open a real transport, discover a droid or send a command implicitly.

## Link watchdog

The session counts how long the robot has gone without answering a state reading. `link_silent_s` and `link_lost` (true after `max_link_loss_s`, 10 s by default) travel in the retained `state`. The switch `cut_on_link_loss` in `config/spot_session.json` is off by default: with it off the watchdog only reports; with it on the keep-alive cuts the session once the link is lost.

## Cut when the broker is lost

`cut_on_broker_loss_s` in `config/spot_session.json` (0 by default: nothing changes) cuts the e-stop endpoint when the connection to the broker has been down for longer than that many seconds, because the bridge no longer hears `cmd/estop` or the global stop meanwhile. The cut happens once per outage and the reason is `broker lost`. A value shorter than the usual network drops of the site would cut the robot for a short loss of the network, so set it with that in mind.

## Reading the state of the robot

The state the gate trusts comes from the `RobotState` of the robot: an e-stop reported as engaged is STOPPED, a body that moves faster than `moving_speed_mps` (0.05 m/s by default) is RUNNING, and a state with neither posture nor velocity is not trusted: whether the robot moves is unknown, so it is not read as free. `unknown_motion_is_idle` set to true reads it as IDLE. A forbidden zone can be given in the fixed frame (`frame` of `ForbiddenZone`: `body` by default, or `odom`); `walk_to` then takes the pose of the robot (`pose_in_odom`) and refuses the walk without it.

## A job whose first attempt left no answer

A job key is handled once. When a key was claimed but no answer was stored (the bridge stopped between the claim and the answer), the repeat of that key is refused with a reason that says the key was already handled and no answer was stored for it, and the action is never sent again. With `HYDRA_UMC_DROIDS_IN_DOUBT_CONSULT=1` (default off) the coordinator instead answers the repeat with the state the droid reported with that repeat (`observed_machine_state`, which the MQTT bridge reads from the Spot session): the answer names it, the reading is stored under the key, and a further repeat gets the same answer. It is a reading, not a decision: the gate is not asked again, nothing is sent and the repeat is never accepted. A repeat that comes with no reported state stays refused. Actions that only reduce risk (hold position, go home) are still forwarded again, with or without the switch. Exercised with a scripted state only.

## Signed commands

Off by default. With `HYDRA_UMC_DROIDS_SIGNED_COMMANDS=yes` every `cmd/job` (an ABORT too) must carry a signature and an expiry, as `docs/BRIDGE_CONTRACT.md` of HYDRA-UMC-SDK describes; the key is in `HYDRA_UMC_DROIDS_COMMAND_KEY_FILE` (at least 32 characters, mode 600), and `HYDRA_UMC_DROIDS_COMMAND_MAX_SKEW_MS` and `HYDRA_UMC_DROIDS_COMMAND_MAX_EXPIRES_MS` set the limits. Without a usable key the bridge does not start. Whoever sends jobs has to sign them before this is switched on.

## Hardware acceptance gate

Before deploying an adapter: select the real transport (Wi-Fi/BT/4G-5G) and its authentication, document the droid's own command interface and every action trigger's real parameter mapping, bind authenticated droid identity, verify stale/disconnected-state behavior, test `HOLD_POSITION` independently as a real safe fallback (the stop command is implemented; the E-Stop keep-alive it should sit beside is not), and perform bench validation before any occupied-space test. The droid's own onboard controller remains responsible for balance and motion safety.

## Following the global stop

The server can announce a global stop on `<mqtt prefix>/safety/estop` (a retained `SafetyState` message: `SAFE_STOP`, later `READY`). This bridge follows it as it comes; `HYDRA_UMC_DROIDS_GLOBAL_STOP` set to `0`, `false`, `no` or `off` switches that off, and then it does not even subscribe to the topic. The server announces the stop as it comes (`HYDRA_UMC_SAFETY_PUBLISH_STOP=0` turns that off), but only while its MQTT bridge is on (off by default): where nothing is announced nothing is refused, unless the strict switch is on. With the access list of the broker on, the user of this bridge must also be allowed to subscribe to `hydra/swarm/safety/estop`. Not tried with a real robot. While the stop is announced a job is refused (an abort is let through).

**Safety note.** The Spot session is not cut as it comes: `cut_on_global_stop` is `false` in `config/spot_session.json`. With `true`, an announced stop also ends the software e-stop endpoint of a configured session, the motors are cut and a standing robot can fall. Check what that does to your robot before you switch it on. The switch of Server Admin `cutOnGlobalStop` can turn the cut on, never off.

## Signed release of the global stop

`HYDRA_UMC_DROIDS_GLOBAL_STOP_KEY_FILE` (not set by default): the file of the key the server signs the announcement with (at least 32 characters, mode 600). Every `SAFE_STOP` is obeyed as before, and only a signed `READY` newer than the last signed announcement ends a stop; the bridge does not start if the file cannot be used.

With the key file, the bridge keeps on disk the newest signed announcement it accepted and the `READY` in force, so an old signed `READY` published again after a restart ends nothing. A file that is damaged, altered or made for another key or topic keeps the bridge still until an operator removes it and restarts; when it cannot be written a `READY` is not believed; a bridge that was stopped starts stopped. Without the variable the file is in `$STATE_DIRECTORY` (systemd), else in `$XDG_STATE_HOME/hydra-umc` or `~/.local/state/hydra-umc`; in a container keep it on a volume. `HYDRA_UMC_DROIDS_GLOBAL_STOP_STATE_FILE` names the file.
