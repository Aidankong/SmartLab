# SmartLab Agent Progress Board

This file is the shared status board for parallel Codex threads working in this
repository. Read it before starting work, update it before editing shared files,
and refresh your section when you pause, finish, or hit a blocker.

## Rules

- Each thread owns one entry under `Active Threads`.
- Use a branch named `codex/<short-task-name>` unless the user requested a
  different branch.
- Before changing files listed by another active thread, add a conflict note in
  both entries or coordinate in that thread.
- Keep `Touched files` current enough for other threads to spot overlap.
- Move finished work to `Completed Threads` with the final branch and verification
  status.
- Do not store secrets, passwords, or private host credentials here.

## Entry Template

```md
### <thread title or task name>

Status: planned | in-progress | blocked | ready-for-review | done
Owner/thread: <thread id or short description>
Branch: codex/<task-name>
Goal: <one sentence>
Touched files:
- <path>
Last update: YYYY-MM-DD HH:MM <timezone>
Next step: <one sentence>
Blockers: none
Notes: <risks, conflicts, handoff details>
```

## Active Threads

### SmartLab LLM Agent and Voice Loop

Status: in-progress
Owner/thread: current Codex thread
Branch: codex/serial-maintenance-console
Goal: Build the first stable Friday brain loop for light control, face welcome
  announcements, and local voice conversation without mechanical-arm control.
Touched files:
- .agents/progress.md
- .gitignore
- AGENTS.md
- README.md
- docs/architecture/README.md
- docs/architecture/hardware-topology.md
- docs/architecture/llm-agent.md
- docs/architecture/mqtt-bridge.md
- docs/architecture/rollout.md
- docs/architecture/ros2-nodes.md
- docs/architecture/smartlab-architecture.html
- docs/architecture/smartlab-report.html
- docs/hardware/assets/rk1126b-door-view-2026-06-02.jpg
- docs/hardware/esphome-lab-light-switch.md
- docs/hardware/materials-status.md
- docs/hardware/orange-pi-face-hub.md
- docs/hardware/rk1126b-door-camera-audio-setup.md
- docs/hardware/rk1126b-serial-maintenance.md
- esphome/.gitignore
- esphome/lab-light-switch.yaml
- esphome/secrets.example.yaml
- orange-pi/web-console/smartlab_web_console.py
- orange-pi/web-console/static/app.js
- orange-pi/web-console/static/index.html
- orange-pi/web-console/static/styles.css
- orange-pi/web-console/tests/test_smartlab_web_console.py
- rk1126b/setup.sh
- rk1126b/face-recognition/S92smartlab-face
- rk1126b/face-recognition/smartlab_face_node.py
- rk1126b/face-recognition/tests/test_face_init_script.py
- rk1126b/face-recognition/tests/test_smartlab_face_node.py
- tools/smartlab_face_client.py
- tools/tests/test_smartlab_face_client.py
- tools/smartlab_serial_gui.py
- tools/tests/test_smartlab_serial_console.py
- tools/tests/test_smartlab_serial_gui.py
- services/llm_agent/smartlab-llm-agent.service
- tools/deploy_llm_agent.py
- tools/tests/test_deploy_llm_agent.py
- rk1126b/wyoming-satellite/smartlab_voice_command_client.py
- rk1126b/wyoming-satellite/smartlab_mqtt_audio_bridge.py
- rk1126b/wyoming-satellite/start.sh
- rk1126b/wyoming-satellite/smartlab-voice.service
- rk1126b/wyoming-satellite/S93smartlab-voice
- rk1126b/wyoming-satellite/tests/test_smartlab_mqtt_audio_bridge.py
- rk1126b/wyoming-satellite/tests/test_voice_init_script.py
- rk1126b/maintenance/tests/test_smartlabctl.py
- rk1126b/wyoming-satellite/tests/test_start_script.py
- services/__init__.py
- services/llm_agent/__init__.py
- services/llm_agent/__main__.py
- services/llm_agent/README.md
- services/llm_agent/agent.py
- services/llm_agent/asr.py
- services/llm_agent/config.py
- services/llm_agent/ha_client.py
- services/llm_agent/http_api.py
- services/llm_agent/llm_client.py
- services/llm_agent/mqtt_tts.py
- services/llm_agent/weather.py
- services/tests/test_llm_agent.py
- services/tests/test_llm_agent_weather.py
- services/tests/test_llm_agent_asr.py
- services/tests/test_llm_agent_http_api.py
- services/tests/test_rk1126b_voice_command_client.py
- homeassistant/automations.yaml
- homeassistant/tests/test_lab_light_automations.py
- tools/deploy_lab_light_esphome.py
- tools/tests/test_deploy_lab_light_esphome.py
- tools/download_friday_wakeword.py
- tools/tests/test_download_friday_wakeword.py
- tools/configure_ollama_lan.py
Last update: 2026-06-06 17:36 Asia/Shanghai
Next step: Commit and push the verified branch to GitHub, then re-seat the
  RK1126B USB camera if live snapshots regress again.
Blockers: RK1126B camera `/dev/video52` is not currently enumerated, so live
  snapshots return 500 until the USB camera is reconnected.
Notes: Ollama on `192.168.10.66` was reconfigured over SSH to listen on
  `0.0.0.0:11434`, and `qwen2.5:14b` is reachable from the SmartLab machine.
  `services.llm_agent` deliberately blocks door, arm, and base tools until a
  safety validator exists. Added `services.llm_agent` HTTP `/api/text` and
  `/api/audio` entrypoints plus an RK1126B one-shot `arecord` upload client.
  Added and deployed `smartlab-llm-agent.service` to `192.168.10.66`; it listens
  on `0.0.0.0:8765` with lazy ASR enabled. The Qwen host has `faster_whisper`
  and `ctranslate2` installed but no internet, so the `Systran/faster-whisper-base`
  model was downloaded on Windows and copied to
  `/opt/smartlab-models/faster-whisper-base`; `/etc/smartlab/llm-agent.env`
  points `SMARTLAB_ASR_MODEL` to that local path and keeps
  `SMARTLAB_ASR_LOCAL_FILES_ONLY=1`. `smartlab_voice_command_client.py` is now
  deployed on RK1126B at `/opt/smartlab-voice/smartlab_voice_command_client.py`;
  remote checks show `rockchip-es8390` capture/playback devices and RK-to-Agent
  `/api/health` returns 200 with `asr_enabled: true`. Live checks: `/api/text`
  returns 200 for chat, `/api/welcome` returns 200 for `Aidan` with `speak:false`,
  `/api/audio` returns 422 for valid silence, `/api/audio` returns 200 for a
  synthesized "ni hao smart lab" WAV with transcript `NI House smart lab`, and
  the RK1126B 2 second no-speak recording uploaded 384044 bytes then returned a
  structured 422 `ASR produced an empty transcript` instead of a traceback.
  Live RK1126B beep-and-record test uploaded a 5 second 960044 byte recording;
  ASR produced transcript `接收一下实验室`, the agent routed it to `query_state`,
  and the request failed as expected because `SMARTLAB_HA_TOKEN` is not yet
  configured. This confirms the speaker prompt, microphone capture, upload,
  ASR, and routing path are active, while ASR phrasing/tool routing still needs
  tuning with cleaner spoken prompts.
  The assistant persona and wake wording are now Friday. The deployed Qwen Agent
  keeps `介绍一下实验室` and the observed ASR mishear `接收一下实验室` on `tool=chat`;
  `查询实验室灯状态` still routes to `query_state` and fails only because the HA
  token is missing. `start.sh` and `smartlab-voice.service` default
  `WAKE_WORD_NAME=friday`, and RK1126B `/opt/smartlab-voice` has the updated
  `start.sh` plus `smartlab_voice_command_client.py`. RK1126B is Buildroot and
  has no `systemctl`, so do not rely on systemd reloads there.
  The RK one-shot client now has built-in readiness prompting:
  `--ready-beeps 3 --beep-device hw:0,0 --pre-record-delay 0.5`. It was
  redeployed to `/opt/smartlab-voice/smartlab_voice_command_client.py`; remote
  help shows the new flags, and a 2 second no-speech run played three beeps,
  recorded 384044 bytes, uploaded to `/api/audio`, and returned the expected
  structured 422 `ASR produced an empty transcript`.
  ASR-polling wake loop is implemented and deployed. Qwen Agent now exposes
  `/api/transcribe` for ASR-only wake chunks and `/api/say` for fixed TTS
  acknowledgements; `/api/say` with `你好主人` returned `tts.success=true`.
  RK1126B `/opt/smartlab-voice/smartlab_voice_command_client.py` now supports
  `--wake-loop`, `--wake-chunk-seconds`, `--wake-words`, `--wake-reply`,
  `--after-wake-delay`, and `--wake-max-checks`. Remote no-speech wake smoke
  test ran one 2 second wake check and exited cleanly.
  Live wake test succeeded in hearing Friday and playing `你好主人`, but command
  ASR captured bad transcripts (`尝尝尝尝尝尝`, `作詞、作曲`) and the router copied
  the placeholder `简短中文回复`. Fixed Agent chat handling so placeholder
  responses are regenerated through the Friday chat prompt, redeployed the Qwen
  Agent, and verified remote `/api/text` for `介绍一下实验室` returns a real lab
  introduction. TTS bridge is running as PID 2436 and wake-loop restarted as PID
  2647 with `--duration 4 --after-wake-delay 2.0`.
  Local wake/command VAD tuning is deployed on RK1126B. The client now has a
  capture lock (`--capture-lock-file /tmp/smartlab-voice-capture.lock`), retries
  transient wake-capture failures, waits after killing stubborn `arecord`
  children, and can skip low-energy wake chunks before remote ASR with
  `--wake-vad-threshold`. Root cause for the earlier `Device or resource busy`
  was concurrent capture: the RK1126B exposes one capture subdevice, and a
  second client or stale `arecord` cannot open it while the loop is recording.
  Remote ambient RMS was measured at about 1229, so the active loop uses
  `--wake-vad-threshold 1800 --vad-threshold 1800`; no-speech command VAD
  returned a 44 byte WAV header only, and the wake log now shows
  `Wake chunk below local VAD threshold; skipping ASR.` The active wake loop is
  PID 3202, and the TTS bridge remains PID 2436.
  Local OpenWakeWord runtime prep is deployed. The Windows workstation downloaded
  aarch64 wheels for `onnxruntime==1.16.3`, `openwakeword==0.6.0`, and required
  inference/import dependencies, then installed them on RK1126B without upgrading
  the board's existing `numpy==1.25.0`. RK1126B import checks pass for
  `numpy`, `onnxruntime`, and `openwakeword`. The OpenWakeWord core assets are
  copied to `/opt/smartlab-voice/wakewords/melspectrogram.onnx` and
  `/opt/smartlab-voice/wakewords/embedding_model.onnx`; `manifest.json` marks
  `friday.onnx` missing. The updated client supports `--wake-mode openwakeword`,
  `--openwakeword-model`, `--openwakeword-threshold`, and
  `--openwakeword-frame-ms`; it converts the RK 48 kHz stereo capture stream to
  16 kHz mono before calling OpenWakeWord. The running loop remains
  `--wake-mode asr` as PID 3772 until a real `friday.onnx` classifier exists.
  Verification: `python -m unittest services.tests.test_llm_agent
  services.tests.test_llm_agent_asr services.tests.test_llm_agent_http_api
  services.tests.test_rk1126b_voice_command_client tools.tests.test_deploy_llm_agent
  tools.tests.test_download_friday_wakeword` passed with 58 tests;
  `python -m unittest discover -s
  rk1126b\wyoming-satellite\tests` passed with 12 tests; py_compile passed for
  changed Python files. Remote `/api/text` checks against `192.168.10.66:8765`
  passed for Friday identity, lab intro chat routing, ASR-misheard intro chat
  routing, and explicit light-state query routing. Remote `/api/health` on
  `192.168.10.66:8765` returns 200 with ASR enabled; second-client lock probe on
  RK1126B returned rc=2 with a clear "already running" message; `git diff
  --check` passed. Final fresh check at 20:00: OpenWakeWord/client tests passed
  with 26 tests, RK1126B start-script tests passed with 12 tests, `git diff
  --check` passed, and Qwen Agent `/api/health` returned 200 with ASR enabled.
  The temporary local wake word has been switched from missing custom Friday to
  official OpenWakeWord `hey_jarvis`. Windows downloaded
  `wakeword-models/hey_jarvis/hey_jarvis_v0.1.onnx` from the official
  dscripka/openWakeWord v0.5.1 release; classifier SHA256 is
  `94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb`. The
  model and shared ONNX feature assets were copied to
  `/opt/smartlab-voice/wakewords/` on RK1126B. The RK client, `start.sh`, and
  `smartlab-voice.service` now default to `hey_jarvis` for wake detection while
  the assistant persona remains Friday. The active RK wake loop is PID 5718 and
  runs `--wake-mode openwakeword --openwakeword-model
  /opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx`; `/tmp/smartlab-wake-loop.log`
  shows `Listening for hey jarvis (2s)...`. OpenWakeWord detector initialization
  was moved outside the polling loop so the ONNX model is reused across wake
  windows instead of reloading every 2 seconds. Final verification at 21:26:
  `python -m unittest services.tests.test_llm_agent
  services.tests.test_llm_agent_asr services.tests.test_llm_agent_http_api
  services.tests.test_rk1126b_voice_command_client tools.tests.test_deploy_llm_agent
  tools.tests.test_download_friday_wakeword` passed with 62 tests;
  `python -m unittest discover -s rk1126b\wyoming-satellite\tests` passed with
  12 tests; py_compile and `git diff --check` passed; Qwen Agent `/api/health`
  returned 200 with ASR enabled.
  New user request: Friday could not answer today's weather because it does not
  know the lab location. Current code inspection confirms `services.llm_agent`
  has light control, light state query, face welcome, say, and chat paths only;
  no lab location config or weather data source exists yet. Proposed next design
  should add location/time context plus a deterministic read-only weather tool,
  then keep the LLM as formatter/router rather than source of weather facts.
  Weather tool is implemented and deployed to Qwen host `192.168.10.66`.
  Defaults: `SMARTLAB_LOCATION_NAME=苏州昆山`, latitude `31.37762`, longitude
  `120.95431`, timezone `Asia/Shanghai`, provider `openmeteo`. Weather phrases
  such as "今天天气怎么样", "今天会下雨吗", "要不要带伞", and "外面冷不冷" now bypass
  Qwen routing and go directly to the read-only Open-Meteo tool for lower
  latency and no hallucinated location. Remote `/api/text` smoke test with
  `speak:false` returned `tool=weather_query` and a real Kunshan weather reply:
  "主人，苏州昆山现在阴，25.6度，体感30度，今天23.9到30.5度，降水98%，风速9.6公里每小时，建议带伞。"
  Final verification: 70 service/voice/deploy tests passed, 12 RK1126B
  start-script tests passed, py_compile passed for changed Python files,
  `git diff --check` passed, Qwen Agent `/api/health` returned 200, and deployed
  `/api/text` weather smoke test returned `success=true` with
  `tool=weather_query`.
  New user request: continue face-recognition debugging and make sure the web
  console is connected end-to-end. Initial repository inspection shows the
  relevant paths are `rk1126b/face-recognition`, `face-recognition`,
  `orange-pi/web-console`, `tools/smartlab_face_client.py`, and
  `docs/hardware/orange-pi-face-hub.md`.
  Live web console reads are connected to Orange Pi face API: health, face
  events, people, announcement config, and event image proxy all return 200.
  Real-time capture is not healthy: Orange Pi `/api/snapshot` originally hung,
  then after backing up `/etc/smartlab/face.env` and changing the CSI pipeline
  from 1280x720 to 800x600 it returns fast 500s with GStreamer allocation
  errors. Kernel/media diagnostics say the Orange Pi CSI sensor is not active.
  RK1126B has Python/OpenCV, models, and historical face data under
  `/opt/smartlab-face`, but no face HTTP service is running; its USB 5MP camera
  was detected at boot then later disconnected, and the current `/dev/v4l/by-id`
  UVC path plus `/dev/video52` are absent. Next code work should make face
  `/api/health` expose camera/poller failure state so the web console reports
  the hardware blocker clearly.
  User reconnected the RK1126B USB camera at 08:13. RK1126B now enumerates the
  5MP USB camera as `/dev/video52`, `/opt/smartlab-vision/capture-door-frame.sh`
  captures a 1280x720 JPEG, OpenCV reads frames, and the updated face node probe
  succeeds. Uploaded the current `smartlab_face_node.py` to RK1126B, configured
  `/etc/smartlab/face.env` with `/dev/video52`, `FACE_POLL=1`,
  `CAMERA_ROTATE=180`, and HA webhook to `192.168.10.55`. Started face API on
  RK1126B and installed `/etc/init.d/S92smartlab-face`; init-script restart
  verified `/api/health` and `/api/snapshot` 200. Orange Pi Web Console now has
  `/etc/smartlab/web-console.env` with `SMARTLAB_FACE_API=http://192.168.10.50:5000`;
  deployed updated console files and verified console health, people, events,
  and event image proxy all return 200 from RK1126B. A 20 second live event
  watch saw no new event, likely because no face was in view during the window.
  Added and deployed web-console health fields for `face.api_base`,
  `face.camera_device`, `face.camera_status`, `face.quality_gate`, and
  recognizer details so the console clearly shows the active 1126 face upstream.
  Verification at 08:31: `python -m unittest orange-pi.web-console.tests.test_smartlab_web_console
  rk1126b.face-recognition.tests.test_smartlab_face_node
  rk1126b.face-recognition.tests.test_face_init_script
  tools.tests.test_smartlab_face_client` passed with 145 tests; py_compile
  passed; `git diff --check` passed with only an LF/CRLF warning for
  `orange-pi/web-console/static/app.js`. Live checks: RK1126B `/api/health`
  200, `/api/snapshot` 200, `/etc/init.d/S92smartlab-face status` running PID
  21938, Orange Pi console `/api/console/health` 200 with face pointed at
  `192.168.10.50`, and console event image proxy 200. Home Assistant API still
  returns 401 in console health until a long-lived token is configured; this
  does not block the HA webhook path used by face welcome automations.
  Do not store host passwords or tokens in this file.
  ASUS migration status at 16:34: Orange Pi is on `192.168.50.55`; Qwen/Friday
  Agent is on static `192.168.50.66` with HA URL and MQTT host updated to
  `192.168.50.55`; RK1126B is on static `192.168.50.50` with face webhook
  updated to Qwen `192.168.50.66` and MQTT audio bridge subscribed to
  `192.168.50.55:1883`. Web Console `http://192.168.50.55:8088` reaches RK face
  health again. HA ESPHome Lab Light config and local ESPHome firmware YAML now
  point at target `192.168.50.60`, but the ESP32 itself is not yet reachable
  from Orange Pi. Do not record WiFi passwords, router credentials, HA tokens,
  ESPHome keys, or host passwords here.
  Verification at 16:36: Qwen `/api/health` on `192.168.50.66` returned 200;
  RK face `/api/health` on `192.168.50.50` returned 200; Web Console
  `/api/console/health` on `192.168.50.55` returned 200 and points face to
  `192.168.50.50`; Qwen-to-HA token probe returned HTTP 200 with
  `switch.lab_light=unavailable`; local ESPHome secrets check is ready, but
  `inspect-api` against `192.168.50.60:6053` failed with socket close and
  Orange Pi neighbor probing showed `192.168.50.60` as failed. Focused tests
  `tools.tests.test_deploy_lab_light_esphome` and
  `homeassistant.tests.test_lab_light_automations` passed; `git diff --check`
  passed with only the existing `.agents/progress.md` CRLF warning.
  ESP32 light migration completed at 17:08. The switch was flashed over USB
  serial `COM6` after forcing a clean rebuild so WiFi secret changes could not
  reuse an old firmware image. Serial logs show the node connected to
  `ASUS_2.4` at `192.168.50.60`; encrypted ESPHome API identity check returned
  `name=smartlab-lab-light`, MAC `24:EC:4A:EE:19:08`, and the expected Lab Light
  entities. HA token probe from Qwen returned HTTP 200 with
  `switch.lab_light=on`. The deploy helper now compiles before upload to avoid
  stale firmware. Verification: `tools.tests.test_deploy_lab_light_esphome` and
  `homeassistant.tests.test_lab_light_automations` passed with 12 tests; `git
  diff --check` passed with only the existing `.agents/progress.md` CRLF
  warning.
  New user request: explain how to enter the console and add a real-time camera
  viewing window. Proposed scope is a console-side snapshot proxy plus a
  frontend live viewer that refreshes the RK1126B camera image without exposing
  the RK service directly to browsers.
  Implemented and deployed the Web Console live camera modal. The console now
  exposes read-only `/api/console/camera/snapshot`, which proxies RK1126B
  `http://192.168.10.50:5000/api/snapshot` through Orange Pi with
  `Cache-Control: no-store`; the overview toolbar has a `实时画面` button that
  opens an in-console modal, refreshes the JPEG every second, and stops polling
  on close/backdrop/Escape. Deployed
  `/opt/smartlab-web-console/smartlab_web_console.py` and static
  `app.js`/`index.html`/`styles.css` to Orange Pi and restarted
  `smartlab-web-console.service`. Verification: initial targeted tests failed
  for missing modal markup and missing snapshot route, then passed after
  implementation; `python -m unittest orange-pi.web-console.tests.test_smartlab_web_console
  rk1126b.face-recognition.tests.test_smartlab_face_node
  rk1126b.face-recognition.tests.test_face_init_script
  tools.tests.test_smartlab_face_client` passed with 147 tests; `node --check`
  for `orange-pi/web-console/static/app.js`, Python `py_compile`, and
  `git diff --check` passed, with only expected LF/CRLF warnings for the static
  files. Live smoke test against
  `http://192.168.10.55:8088/api/console/camera/snapshot` returned HTTP 200
  `image/jpeg`, `Content-Length: 91965`, JPEG magic `FF D8 FF`, and a nonblank
  door-area frame with timestamp `2026-06-04 08:40:30`. The deployed index and
  app.js contain the new modal/button/endpoint. HA health still reports 401
  until a long-lived token is configured, but face camera status is OK.
  New user request: the camera has been repositioned and needs rotation control
  in the console. Current snapshot comparison suggests the visually correct
  final orientation corresponds to setting the RK face service rotation to
  `90` degrees from the current process configuration. Planned touched files
  remain the RK face node/tests, Orange Pi web console backend/static/tests,
  docs/hardware/orange-pi-face-hub.md, and `.agents/progress.md`.
  Implemented and deployed camera rotation control. RK1126B face node now
  exposes `/api/camera/config` GET/POST, reports `camera_rotate` in
  `/api/health`, applies rotation to the running `CameraReader`, and persists
  `CAMERA_ROTATE` in `/etc/smartlab/face.env`. Orange Pi Web Console now
  proxies `/api/console/camera/config`; remote rotation changes are allowed
  when no console admin token is configured, and require
  `X-SmartLab-Admin-Token` when a token is configured. The live-camera modal now
  has `0/90/180/270` buttons and a recommended `90` button. Deployed
  `rk1126b/face-recognition/smartlab_face_node.py` to RK1126B and restarted
  `/etc/init.d/S92smartlab-face`; deployed Web Console backend/static files to
  Orange Pi and restarted `smartlab-web-console.service`. Set current rotation
  to `90`; direct RK config, console config, and console health all report 90,
  `/etc/smartlab/face.env` contains `CAMERA_ROTATE="90"`, and after an RK face
  service restart it stayed at 90. Live snapshot via
  `http://192.168.10.55:8088/api/console/camera/snapshot` returned HTTP 200
  `image/jpeg` with about 93 KB and visually showed the door upright. Final
  verification: `python -m unittest orange-pi.web-console.tests.test_smartlab_web_console
  rk1126b.face-recognition.tests.test_smartlab_face_node
  rk1126b.face-recognition.tests.test_face_init_script
  tools.tests.test_smartlab_face_client` passed with 153 tests; `node --check`,
  Python `py_compile`, and `git diff --check` passed, with only expected
  LF/CRLF warnings for static files. Also fixed Web Console auth-failure POST
  handling to discard request bodies before returning 403, eliminating Windows
  test connection resets.
  New user report: the `90` degree image size looks wrong. Investigation shows
  the live snapshot now correctly returns a portrait JPEG of `720x1280`, while
  the Web Console live-camera modal still uses a fixed `16:9` frame. Root cause
  is frontend sizing, not RK rotation or snapshot generation.
  Fixed Web Console live-camera modal sizing. `app.js` now reads
  `cameraLiveImage.naturalWidth/naturalHeight` on each successful frame load,
  sets `--camera-live-aspect`, toggles `camera-portrait`/`camera-landscape` on
  the modal, and includes the live frame size in the status text. `styles.css`
  now uses `aspect-ratio: var(--camera-live-aspect, 16 / 9)` and narrows
  portrait modals to avoid placing the current `720x1280` stream inside a wide
  landscape box. Deployed updated Web Console files to Orange Pi and restarted
  `smartlab-web-console.service`. Verification: targeted aspect contract test
  failed before the implementation and passed after; full
  `orange-pi.web-console.tests.test_smartlab_web_console` passed with 101
  tests; `node --check`, Python `py_compile`, and `git diff --check` passed
  with only expected LF/CRLF warnings for static files. Live smoke test confirms
  deployed JS/CSS include `updateCameraFrameAspect`, `naturalWidth`,
  `camera-portrait`, and dynamic aspect CSS; current snapshot remains
  `image/jpeg` at `720x1280`, rotation config remains `90`.
  New user report: standing at the door did not trigger face recognition. Initial
  console health shows the RK1126B face service and camera are reachable, but
  recent face events are old and there is no 2026-06-04 event yet; this points
  first at live detection/framing/poller behavior rather than a simple known-face
  match failure.
  Root cause found and partially fixed: after setting `CAMERA_ROTATE=90`, the
  RK face detector was still forcing the portrait `720x1280` camera image into a
  landscape `640x480` tensor, distorting faces before YuNet. Updated
  `FaceDetector` to letterbox with preserved aspect ratio and map boxes/landmarks
  back to source coordinates; deployed the fix to RK1126B and restarted
  `/etc/init.d/S92smartlab-face`. Live retest detected faces and the poller wrote
  new 2026-06-04 events, proving capture/detection/event storage works again.
  The latest doorway event `20260604_094516_ad0e8773` is still classified
  `unknown` with match confidence `0.191`, so remaining work is identity
  enrollment/lighting/framing rather than service availability. Verification:
  `python -m unittest rk1126b.face-recognition.tests.test_smartlab_face_node
  rk1126b.face-recognition.tests.test_face_init_script
  tools.tests.test_smartlab_face_client` passed with 53 tests; `py_compile` and
  `git diff --check` passed, with only expected CRLF warnings for web-console
  static files.
  New user report: synchronous event annotation failed/rejected, and the user
  suggested adding manual photo upload. Current design direction is to keep the
  RK registration API as the source of truth, add an Orange Pi console proxy for
  image uploads, and expose a small console form for adding samples to an
  existing or new person.
  Implemented and deployed manual face photo upload in the Web Console. Orange
  Pi now exposes authorized POST `/api/console/faces/register`, which forwards
  raw multipart uploads to RK1126B `/api/register` with a body-size limit. The
  face workbench now has a `手动上传样本` panel with existing/new person, optional
  greeting, image file, upload button, and status badge; upload success refreshes
  people/events. Deployed `smartlab_web_console.py`, `static/index.html`,
  `static/app.js`, and `static/styles.css` to `/opt/smartlab-web-console` on
  Orange Pi and restarted `smartlab-web-console.service`. Verification:
  targeted upload tests passed, full `python -m unittest
  orange-pi.web-console.tests.test_smartlab_web_console` passed with 106 tests,
  combined web/face/client tests passed with 159 tests, `node --check`,
  `py_compile`, and `git diff --check` passed. Live smoke: deployed page/static
  contain the upload panel and endpoint, remote POST without token returns 403,
  and loopback invalid-image upload returns HTTP 400 `invalid image`, proving the
  route reaches RK without creating a sample. Console health shows face/camera OK
  with `camera_rotate=90`; top-level health remains false only because Home
  Assistant is still unauthorized/down.
  User reported upload/test actions failing. Root cause: Orange Pi Web Console
  had no `SMARTLAB_CONSOLE_ADMIN_TOKEN` configured, so every non-loopback
  maintenance/write request returned HTTP 403 by design. Generated and configured
  a new admin token in `/etc/smartlab/web-console.env` without recording the
  token value here, restarted `smartlab-web-console.service`, and verified:
  remote no-token preview still returns 403, remote token-authenticated preview
  returns HTTP 200, and remote token-authenticated invalid-image registration
  reaches RK1126B and returns HTTP 400 `invalid image`.
  New user request: remember the admin token after page refresh. Current tests
  intentionally forbid `localStorage`, so the next change needs to revise that
  contract and keep token persistence browser-local only, without storing token
  values in repo or progress notes.
  Implemented and deployed browser-local admin-token persistence. Web Console
  now loads `smartlab.adminToken` from `localStorage` on startup, saves the
  current token on input/change and before authenticated requests, and removes
  the stored token when the input is cleared. Verification: targeted token
  persistence tests passed, full `python -m unittest
  orange-pi.web-console.tests.test_smartlab_web_console` passed with 107 tests,
  `node --check`, Python `py_compile`, and `git diff --check` passed. Deployed
  `static/app.js` to Orange Pi and restarted `smartlab-web-console.service`;
  live probes confirmed `/static/app.js` contains the new storage functions and
  `/api/console/health` returns HTTP 200.
  New user report: Web Console test announcement has long latency, and face
  recognition precision/speed may need improvement. Next step is evidence
  gathering across Orange Pi preview route, Qwen/TTS endpoint, RK camera
  snapshot, face detector, recognizer thresholds, and recent event confidence.
  Latency/root-cause findings: Web Console preview POST to Orange Pi and MQTT
  publish takes only 24-69 ms, so the page/Orange Pi path is not the delay.
  RK1126B Piper CLI loads the voice model for each uncached phrase and measured
  about 2.1 seconds for a short Chinese phrase. Implemented and deployed a
  Piper wav cache in `smartlab_mqtt_audio_bridge.py`, lowered default Piper
  lead silence from 1.5s to 0.2s, set bridge cooldown to 0, updated
  `/etc/smartlab/voice.env`, restarted the MQTT audio bridge, and prewarmed
  common phrases. Live RK timing with real Piper and mocked playback measured
  first synthesis at 2.099s and second cached use at 0.002s; active bridge now
  runs with `--piper-lead-silence-seconds 0.2 --tts-cache-dir
  /tmp/smartlab-tts-cache --cooldown-seconds 0`.
  Face findings: snapshot is about 56-139 ms and recognize is about 138-202 ms,
  so face pipeline speed is acceptable. Changed RK1126B runtime face config to
  `POLL_INTERVAL=0.5` for faster polling and raised `FACE_MIN_FACE_WIDTH` /
  `FACE_MIN_FACE_HEIGHT` to 80 to filter tiny false detections while keeping
  `SIMILARITY_THRESHOLD=0.45`. Current accuracy bottleneck is sample quality:
  recent door event confidence for aidan was only 0.191 with only 3 known
  samples total, so lowering similarity threshold would risk false positives.
  Verification: `python -m unittest discover -s
  rk1126b/wyoming-satellite/tests` passed with 14 tests; face node/init tests
  passed with 44 tests; py_compile passed for the MQTT audio bridge;
  `git diff --check` passed with only existing LF/CRLF warnings for Web Console
  static files. Live probes confirmed face health OK with min face size 80 and
  MQTT preview requests returning 200.
  New user request: add a Web Console "use current camera frame as sample"
  workflow. Planned implementation: reuse `/api/console/camera/snapshot` to
  fetch the current JPEG in the browser, then submit it through the existing
  authorized `/api/console/faces/register` multipart proxy with the selected or
  newly entered person name and optional greeting.
  Implemented and deployed current-camera-frame enrollment in the Web Console.
  The manual upload panel now includes `captureCurrentFrameSample`, which
  fetches `/api/console/camera/snapshot`, submits the JPEG as
  `current-camera-frame.jpg` through the existing authorized
  `/api/console/faces/register` route, and refreshes people/events on success.
  Verification: targeted red/green JS/markup tests passed, full
  `python -m unittest orange-pi.web-console.tests.test_smartlab_web_console`
  passed with 108 tests, `node --check`, Python `py_compile`, and
  `git diff --check` passed with only existing LF/CRLF warnings for Web Console
  static files. Deployed `index.html`, `app.js`, and `styles.css` to Orange Pi,
  restarted `smartlab-web-console.service`, confirmed service active, live root
  page contains the new button id, live JS contains `captureCurrentFrameSample`,
  and `/api/console/health` returns HTTP 200. Did not auto-submit a real current
  frame during verification to avoid polluting the face database before the
  operator is positioned in front of the camera.
  User report: current-frame enrollment returned `no face detected`. Need to
  gather live evidence from the same RK1126B snapshot before changing detector
  thresholds or registration behavior.
  Diagnosis: the current 13:48 live snapshot from
  `/api/console/camera/snapshot` contains the door/ceiling/table but no visible
  person. RK-side offline detection on that same snapshot found 0 faces at
  thresholds 0.88, 0.8, 0.75, 0.65, and 0.5, confirming the error is caused by
  no detectable face in the captured frame rather than the current registration
  threshold, token, or proxy route. At 13:56 the operator reported standing in
  front of the camera; next check should compare the new live frame against the
  RK detector output before changing registration logic. The 13:51 retest frame
  contains the operator at the door; current live `/api/recognize` returns
  `faces: 0`. Offline YuNet reproduction shows current 640x480 detector input
  sees the face only at confidence 0.8445, below the active 0.88 threshold.
  With portrait-friendly 720x960 detector input, the same face reaches about
  0.909 confidence, but the current 80x80 minimum face-size gate would still
  reject the 48x59 doorway face. Planned runtime-only tune: set detector input
  to 720x960 and face-size gate to 45x55 while keeping detector confidence at
  0.88. Runtime tune applied to RK1126B `/etc/smartlab/face.env` and
  `/etc/init.d/S92smartlab-face restart` returned success with new PID 3413.
  Verification on the saved 13:51 standing frame now returns `faces: 1`,
  detector confidence about 0.909, no quality-gate filtering, and an `unknown`
  event instead of `no face detected`. A later 14:00 snapshot had no operator in
  frame, so it correctly returned `faces: 0`. User's next goal is to improve
  detection efficiency and reduce latency. Candidate design is ROI-first
  detection on RK1126B: reuse recent successful face/person regions or a
  configured doorway ROI before falling back to full-frame YuNet, and only add a
  lightweight person detector if measured latency still needs it. User approved
  the ROI-first direction. Local implementation adds `FaceRoiPlanner`,
  normalized `FACE_ROI_BOX`, recent-face ROI reuse, full-frame fallback,
  detection metadata, health exposure, and docs/default setup env. A first
  deployment showed stable ROI detection but limited latency improvement because
  the ROI crop still used the full `720x960` YuNet tensor. Follow-up
  implementation added per-call detector input sizes and configured ROI
  candidates to use `FACE_ROI_DETECTOR_WIDTH=360` and
  `FACE_ROI_DETECTOR_HEIGHT=480`, while full-frame fallback remains `720x960`.
  A quality-fallback fix was added so tiny ROI false positives that fail the
  face quality gate do not block full-frame fallback. `FaceDetector.detect` now
  serializes OpenCV YuNet calls with a lock because the poller and HTTP handlers
  share one detector object. Verification before deployment: `python -m unittest
  rk1126b.face-recognition.tests.test_smartlab_face_node
  rk1126b.face-recognition.tests.test_face_init_script
  tools.tests.test_smartlab_face_client` passed with 59 tests;
  `python -m unittest orange-pi.web-console.tests.test_smartlab_web_console`
  passed with 108 tests; `py_compile` and `git diff --check` passed, with only
  pre-existing Web Console static CRLF warnings. Deployed `smartlab_face_node.py`
  to RK1126B and updated `/etc/smartlab/face.env` with
  `FACE_ROI_BOX=0.14,0.43,0.67,0.90`, ROI input `360x480`, and existing portrait
  full-frame detector/quality settings; `smartlab-face` restarted successfully
  as PID 4908. Deployed Web Console `smartlab_web_console.py` and `static/app.js`
  to Orange Pi as root and restarted `smartlab-web-console.service`
  successfully. Live verification against the saved 13:51 doorway frame: first
  static ROI request took about 945 ms, then recent ROI requests were mostly
  about 590-720 ms, all returning `faces=1`, `recognized=1`, `name=aidan`, and
  `detection.mode=roi`. Orange Pi `/api/console/health` now exposes
  `face.roi.enabled=true`, `roi_input_size=[360,480]`, and the deployed JS
  contains `formatRoiStatus` and `ROI input`.
  New user request: HA light firmware is flashed; connect the Friday voice
  control chain for turning the lab light on/off. Planned shortest path is to
  confirm the HA entity ID, confirm/configure the Qwen Agent HA base URL and
  token, verify `/api/text` routes "开灯/关灯" to HA service calls, then run a
  live voice smoke test from RK1126B if text control succeeds.

  Home Assistant long-lived token is now configured for the Qwen-hosted
  Friday/LLM agent without recording the token value. Created the HA token for
  the `RoboticLab` user with client name `SmartLab Friday LLM Agent`, backed up
  HA auth storage, restarted `smartlab-homeassistant`, verified the token can
  read `switch.lab_light`, wrote `SMARTLAB_HA_TOKEN` into
  `/etc/smartlab/llm-agent.env` on `192.168.10.66`, backed up that env file,
  and restarted `smartlab-llm-agent`. Fresh `/api/text` state-query smoke test
  returned `success=true`, `tool=query_state`, `entity_id=switch.lab_light`,
  and state `on`; no physical relay toggle was performed in this verification.

  Live light-control closure after the switch came online: `/api/text` with
  `speak:false` successfully queried `on`, turned the light on with confirmed
  `state=on`, turned the light off with confirmed `state=off`, and ended at
  `state=off`. RK1126B wake loop live tests succeeded for voice "开灯" and
  "关灯": OpenWakeWord detected `hey_jarvis`, ASR transcripts included `開燈`
  and `關燈`, the Agent routed both to `light_control`, HA confirmed the target
  state, and Friday replied with the success messages. A short 2.5 second
  post-command cooldown still allowed echo/background false wake triggers, so
  `smartlab_voice_command_client.py` now supports `--post-command-cooldown`
  with an 8.0 second runtime cooldown; deployed to RK1126B and restarted the
  active wake loop as PID 8395. Final state query returned `switch.lab_light`
  `off`; Qwen Agent `/api/health` returned 200 with ASR enabled; focused tests
  passed with 53 tests; py_compile and `git diff --check` passed with only
  line-ending warnings.
  User suspected the lab light switch dropped offline again at 19:51. Read-only
  diagnostics showed Friday/HA currently reports `switch.lab_light=off`, Qwen
  and Orange Pi can both connect to `192.168.10.60:6053` and `:80`, Orange Pi ARP
  sees MAC `24:ec:4a:ee:19:08`, and recent HA logs had no ESPHome disconnect
  errors. HA recorder did show two brief `unavailable` transitions around
  19:50:33 and 19:51:13 followed by recovery and rapid on/off state updates.
  A 60 second monitor sampled 12 times and stayed stable at `off` with port 6053
  reachable throughout, so this looks like a transient ESPHome reconnect rather
  than a current outage.
  User asked why the Web Console Home Assistant card still showed "需要登录".
  Root cause: Web Console probes `/api/` without a browser session or HA token;
  HA correctly returns 401, and the console intentionally treats that as
  reachable-but-auth-required rather than down. Updated the frontend wording to
  "在线/需登录" and added an Access row explaining that HA is online but opening
  the HA page still requires a browser login. Deployed `static/app.js` to Orange
  Pi and restarted `smartlab-web-console.service`; `/api/console/health` still
  reports `status=auth_required`, `reachable=true`, `http_status=401`, which is
  expected for an authenticated HA instance.
  Added and deployed HA automation `scheduled_lab_light_off_2200`, alias
  `定时 - 22点关闭实验室灯`, which runs daily at `22:00:00` and calls
  `switch.turn_off` on `switch.lab_light`. Deployed
  `homeassistant/automations.yaml` to Orange Pi
  `/opt/smartlab-hub/homeassistant/config/automations.yaml`, backed up the
  previous file, and restarted `smartlab-homeassistant`. HA API verification
  found the loaded automation entity
  `automation.ding_shi_22dian_guan_bi_shi_yan_shi_deng` in state `on` with
  automation id `scheduled_lab_light_off_2200`; HA time zone is
  `Asia/Shanghai`. Verification: `homeassistant.tests.test_lab_light_automations`
  plus `services.tests.test_llm_agent` passed with 25 tests, and
  `git diff --check` passed with only line-ending warnings.
  Face welcome outage diagnosis on 2026-06-05: RK1126B face recognition was not
  down; events for `aidan` were generated at 09:55, and the face webhook call did
  not log transport errors. The broken part was the announcement output path:
  RK1126B had no running MQTT audio bridge and no Buildroot init script for it,
  while the face node was still configured to call a Home Assistant webhook even
  though the deployed HA automations did not include a face-announcement webhook.
  Added repo-tracked `rk1126b/wyoming-satellite/S93smartlab-voice`, updated
  `rk1126b/setup.sh` to install it on non-systemd boards, deployed it to
  `/etc/init.d/S93smartlab-voice`, and started the bridge as PID 1590. Updated
  RK1126B `/etc/smartlab/face.env` so `HA_WEBHOOK` points to Qwen
  `http://192.168.10.66:8765/api/welcome`, then restarted `smartlab-face` as
  PID 1606. Live simulated face webhook returned `success=true` with
  `tool=face_welcome`, MQTT publish succeeded, and `/tmp/smartlab-voice.log`
  recorded `Playing alert: ...`. Remote checks passed for `S93` shell syntax,
  `start.sh` bash syntax, face health, Qwen health, and console face health.
  Local verification: `python -m unittest discover -s
  rk1126b\wyoming-satellite\tests` passed with 16 tests; face init tests passed
  with 2 tests; `services.tests.test_llm_agent` and
  `services.tests.test_llm_agent_http_api` passed with 31 tests; `py_compile`
  passed; `git diff --check` passed with only line-ending warnings.
  Added and deployed HA automation `scheduled_lab_light_on_0750`, alias
  `定时 - 7点50打开实验室灯`, which runs daily at `07:50:00` and calls
  `switch.turn_on` on `switch.lab_light`. Deployed
  `homeassistant/automations.yaml` to Orange Pi
  `/opt/smartlab-hub/homeassistant/config/automations.yaml`, backed up the
  previous file as
  `/opt/smartlab-hub/homeassistant/config/automations.yaml.codex-20260605-100916.bak`,
  and restarted `smartlab-homeassistant`. HA API verification found the loaded
  automation entity `automation.ding_shi_7dian_50da_kai_shi_yan_shi_deng` in
  state `on`; the 22:00 off automation also remains `on`, and HA time zone is
  `Asia/Shanghai`. Local verification: `python -m unittest
  homeassistant.tests.test_lab_light_automations services.tests.test_llm_agent`
  passed with 26 tests; YAML parse check found 7 automations; `git diff --check`
  passed with only line-ending warnings.
  Read-only face announcement check at 10:52: RK1126B face webhook points to
  Qwen `http://192.168.10.66:8765/api/welcome`. Local face announcement config
  still contains `aidan` -> `欢迎回来，Aidan`, `张立君` -> `原谅我中文不太好`, and
  unknown visitor text `注意，检测到陌生人进入实验室`, but the actual current audio
  path is generated by Qwen. Dry-run `/api/welcome` returned
  `欢迎 Aidan，期待与您合作。` for `aidan` and `检测到未知访客，请查收。` for unknown.
  `/tmp/smartlab-voice.log` shows the latest actual played face alerts at
  10:50:19 and 10:50:48 were `检测到未知访客，请查收。`; recent face events around
  10:51 were classified as `unknown`.

  Publish-prep verification on 2026-06-06: updated runtime defaults and docs to
  the ASUS lab network (`192.168.50.0/24`) while leaving historical progress and
  old plan records intact. Deployed the latest LLM Agent to Qwen host
  `192.168.50.66`; a UTF-8 `/api/text` state-query smoke test for "is the lab
  light on" returned `tool=query_state` and HA state `on` for
  `switch.lab_light`. Read-only live checks also passed for LLM Agent health,
  Web Console health at `192.168.50.55:8088`, and ESPHome API identity for
  `smartlab-lab-light` at `192.168.50.60`. Local verification passed: 71
  service/voice tests, 69 tool/HA/maintenance tests, 111 Web Console tests, 50
  RK1126B face tests, 16 RK1126B voice tests, Python `py_compile`, `node
  --check`, and `git diff --cached --check`. Staged secret scan found no JWTs or
  real HA/ESPHome secrets; only `esphome/secrets.example.yaml` and wake-word
  downloader/test files matched expected secret/model-related filenames.

### Thread coordination board

Status: done
Owner/thread: current setup thread
Branch: current working tree
Goal: Add a shared progress board so parallel development threads can see each
  other's status.
Touched files:
- AGENTS.md
- .agents/progress.md
Last update: 2026-06-02 15:30 Asia/Shanghai
Next step: Ask future threads to read and update this file at start, pause, and
  completion.
Blockers: none
Notes: Initial coordination convention only; no product code changed.

## Blocked / Needs Attention

No blocked threads recorded yet.

## Completed Threads

### SmartLab Handover Rename

Status: done
Owner/thread: current Codex handover rename thread
Branch: codex/serial-maintenance-console
Goal: Rename the handover package folder and HTML entry file so both include
  the SmartLab project name.
Touched files:
- .agents/progress.md
- SmartLab_handover_2026-06-11/**
Last update: 2026-06-12 15:30 Asia/Shanghai
Next step: Review `SmartLab_handover_2026-06-11/SmartLab_HANDOVER_OVERVIEW.html`,
  then zip the `SmartLab_handover_2026-06-11` folder if it looks good.
Blockers: none
Notes: Renamed the package folder from `handover_2026-06-11` to
  `SmartLab_handover_2026-06-11` and the HTML entry file to
  `SmartLab_HANDOVER_OVERVIEW.html`. Updated README, validation summary,
  manifest, and progress-board references. Verification: old package path is
  absent; new package and HTML file exist; HTML parser found 15 local links and
  no missing local links; manifest has 92 rows matching all package files
  excluding itself.

### SmartLab Formal Handover Package

Status: done
Owner/thread: current Codex handover-packaging thread
Branch: codex/serial-maintenance-console
Goal: Build a clean zip-ready `SmartLab_handover_2026-06-11` folder with readable HTML and Markdown handover docs, excluding private/sensitive scan reporting from the handover materials.
Touched files:
- .agents/progress.md
- SmartLab_handover_2026-06-11/**
- handoff/**
Last update: 2026-06-11 17:25 Asia/Shanghai
Next step: Review `SmartLab_handover_2026-06-11/SmartLab_HANDOVER_OVERVIEW.html`, then zip the `SmartLab_handover_2026-06-11` folder if it looks good.
Blockers: none
Notes: Created `SmartLab_handover_2026-06-11/` in the same style as `IMUGlove/handover_2026-06-11`, with `README_HANDOVER.md`, `SmartLab_HANDOVER_OVERVIEW.html`, `FILE_MANIFEST.csv`, curated docs, service/config/source snapshots, host tools, references, and validation summary. Removed the earlier temporary `handoff/` directory so the official package has no internal review report. Verification: folder exists with 93 files; manifest has 92 rows and matches all package files excluding itself; HTML parser found title `SmartLab 项目交接文档`, 15 local links, no missing local links, and no unmatched tags; package file list contains no runtime cache/build/database/private-data paths; final scan found no copied non-WiFi ESPHome runtime secret values, default Orange Pi password text, private-key blocks, PAT/JWT/AWS/OpenAI-style token patterns, or old `handoff/` directory.

### SmartLab Handoff Sensitive Info Review

Status: done
Owner/thread: current Codex handoff-prep thread
Branch: codex/serial-maintenance-console
Goal: Check the repository for handoff-sensitive information excluding WiFi passwords, then assemble a handoff folder with the files and notes the next maintainer needs.
Touched files:
- .agents/progress.md
- handoff/2026-06-11-smartlab-handoff/**
Last update: 2026-06-11 16:55 Asia/Shanghai
Next step: Hand off runtime credentials and private face data through a controlled channel, then rotate default/shared passwords.
Blockers: none
Notes: Superseded by `SmartLab_handover_2026-06-11/`; the temporary `handoff/` directory was removed so the official package is the only handover folder to zip. Internal review work was used only to guide package curation and is not part of the formal handover documents.

### SmartLab Console HA Status and Link

Status: done
Owner/thread: current Codex thread
Branch: codex/serial-maintenance-console
Goal: Make the SmartLab Web Console report Home Assistant as reachable when it
  is up but requires auth, and add a direct browser-safe jump link to HA.
Touched files:
- .agents/progress.md
- orange-pi/web-console/smartlab_web_console.py
- orange-pi/web-console/static/app.js
- orange-pi/web-console/static/index.html
- orange-pi/web-console/static/styles.css
- orange-pi/web-console/tests/test_smartlab_web_console.py
Last update: 2026-06-04 15:28 Asia/Shanghai
Next step: Use `http://192.168.10.55:8088/` for the SmartLab console and its
  Home Assistant button to jump to `http://192.168.10.55:8123`.
Blockers: none
Notes: Conflict/coordination note: the active SmartLab LLM Agent and Voice Loop
  entry already lists the same Web Console files. This was a user-requested
  follow-up on the same console surface in the current thread. Deployed to
  Orange Pi and restarted `smartlab-web-console.service`; live
  `/api/console/health` now returns `ok=true`,
  `homeassistant.status=auth_required`, `reachable=true`,
  `auth_required=true`, `http_status=401`, `url=http://192.168.10.55:8123`, and
  `configured_url=http://127.0.0.1:8123`. Local verification:
  `python -m unittest orange-pi.web-console.tests.test_smartlab_web_console`
  passed with 111 tests; `node --check`, `py_compile`, and `git diff --check`
  passed with only line-ending warnings.

### ESPHome Lab Light Switch

Status: done
Owner/thread: current ESP32-C3 / HA integration thread
Branch: codex/serial-maintenance-console
Goal: Flash the ESP32-C3 light switch with ESPHome and integrate it into Home
  Assistant as `switch.lab_light`.
Touched files:
- .agents/progress.md
- esphome/lab-light-switch.yaml
- esphome/secrets.yaml
- esphome/2.??????????txt
- esphome/1.???????png
- docs/hardware/esphome-lab-light-switch.md
- homeassistant/tests/test_lab_light_automations.py
- tools/deploy_lab_light_esphome.py
- tools/tests/test_deploy_lab_light_esphome.py
Last update: 2026-06-04 14:45 Asia/Shanghai
Next step: Optional controlled relay toggle from HA UI or with a HA token when
  the operator is ready to change the physical light state.
Blockers: none
Notes: Wi-Fi password and ESPHome API key remain only in ignored local or HA
  runtime config; do not record or print secret values. Manual flashing
  completed externally after wiring debug. ESPHome API verification on
  `192.168.10.60:6053` succeeded with `name=smartlab-lab-light`,
  `friendly_name=Lab Light`, MAC `24:EC:4A:EE:19:08`, ESPHome `2026.5.2`, and
  entities including `SwitchInfo: Lab Light`. State probe returned online true,
  Wi-Fi signal about `-30 dBm`, switch state `False`, SSID `Mi-J7792G`, and IP
  `192.168.10.60`. Home Assistant Docker container `smartlab-homeassistant` on
  Orange Pi `192.168.10.55` now has an ESPHome config entry for Lab Light,
  unique ID `24:ec:4a:ee:19:08`, host `192.168.10.60`, and device name
  `smartlab-lab-light`. HA entity registry now maps the ESPHome switch to
  `switch.lab_light`, matching existing voice automations; recorder shows
  `switch.lab_light` moved from `unavailable` to `off`. HA storage backups were
  left on Orange Pi next to the edited `.storage` files.

### Local LLM Model Evaluation

Status: done
Owner/thread: current Codex model-selection thread
Branch: codex/serial-maintenance-console
Goal: Compare newly requested Gemma/Gemma-family 12B and Qwen2.5 14B for the
  SmartLab local brain role.
Touched files:
- .agents/progress.md
Last update: 2026-06-04 08:03 Asia/Shanghai
Next step: Keep Qwen2.5-14B as the primary SmartLab brain unless a staged
  Gemma 4 12B A/B test proves better Chinese routing, latency, and stability.
Blockers: none
Notes: Evaluation only; no product-code edits. Verified public model facts from
  Google, Ollama, Qwen, and Hugging Face sources, and confirmed the local Ollama
  host currently has `qwen2.5:14b` Q4_K_M installed with the SmartLab LLM Agent
  health endpoint returning OK.

### SmartLab Web Console Deployment

Status: done
Owner/thread: Codex web console deployment follow-up
Branch: codex/serial-maintenance-console
Goal: Publish the Orange Pi SmartLab Web Console work and keep deployment
  status visible for follow-up review.
Touched files:
- .agents/progress.md
- .gitignore
- docs/hardware/orange-pi-face-hub.md
- orange-pi/web-console/smartlab_web_console.py
- orange-pi/web-console/static/index.html
- orange-pi/web-console/static/styles.css
- orange-pi/web-console/static/app.js
- orange-pi/web-console/smartlab-web-console.service
- orange-pi/web-console/tests/test_smartlab_web_console.py
- tools/create_smartlab_web_shortcut.ps1
Last update: 2026-06-03 Asia/Shanghai
Next step: Review draft PR https://github.com/Aidankong/SmartLab/pull/1 and
  configure a Home Assistant token if HA status should be green in the console.
Blockers: none
Notes: Draft PR created at https://github.com/Aidankong/SmartLab/pull/1.
  Orange Pi deployment at `http://192.168.10.55:8088/` is active. Remote face
  annotation writes, announcement saves, preview announcements, and service
  restarts require the session-only admin token unless called from loopback.
  Home Assistant still reports `401 Unauthorized` in console health until an HA
  token is configured. Verification passed: web-console tests 94 OK,
  face-recognition tests 39 OK, PC tool tests 33 OK, py_compile, node check,
  PowerShell shortcut parse, browser/deployed probes, and final integrated
  review.
