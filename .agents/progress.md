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

### ESPHome Lab Light Switch

Status: in-progress
Owner/thread: current ESP32-C3 / HA integration thread
Branch: codex/serial-maintenance-console
Goal: Flash the ESP32-C3 light switch with ESPHome and integrate it into Home
  Assistant as `switch.lab_light`.
Touched files:
- .agents/progress.md
- esphome/lab-light-switch.yaml
- esphome/secrets.yaml
- esphome/2.重要开发说明.txt
- esphome/1.开发说明.png
- docs/hardware/esphome-lab-light-switch.md
- homeassistant/tests/test_lab_light_automations.py
- tools/deploy_lab_light_esphome.py
- tools/tests/test_deploy_lab_light_esphome.py
Last update: 2026-06-03 Asia/Shanghai
Next step: Keep the swapped TX/RX orientation and IO0/IO9 shorted to GND, then
  verify with a meter that RST/EN is high, IO0/IO9 is low, 3.3V is stable, and
  GND is common. Focus on the ESP32-C3 TX-to-CH340-RX path/header orientation
  because high-baud probing now indicates download mode but no sync reply.
Blockers: COM5/CH340 is visible, but esptool and Espressif Download Tool both
  fail to sync with ESP32-C3. Download Tool reports `IOError: the serial port
  should probably be removed` and `ESP32C3 Chip sync error esp_sync_blocking`,
  suggesting no ROM bootloader handshake or USB/power drop during flashing.
  On 2026-06-03, Codex retried `esptool` with `default-reset` and `no-reset`
  against the ESPHome factory image at `0x0`; both attempts failed before
  writing with `No serial data received`. After the operator held IO0/IO9 low
  and pulsed RST/EN, Codex retried two more `no-reset` write windows; both still
  failed with `No serial data received`. A 15 second raw COM5 read at 115200
  also returned 0 bytes after reset, so TX/RX/GND/3.3V/power/reset wiring is the
  next suspect. After the operator swapped TX/RX, `no-reset` flashing still
  returned `No serial data received`; `default-reset` returned
  `Invalid head of packet (0xF4)`, and a raw 115200 read captured 470 bytes of
  non-text serial data. This suggests the serial RX path is now seeing signal,
  but the ESP32-C3 is still not in a clean ROM download mode. After IO0/IO9 was
  held low and RST/EN was pulsed again, another `no-reset` flash and a long
  `chip-id` window still returned `No serial data received`; `--trace` with
  `default-reset` repeatedly read invalid `0xF4`/`eff7...` bytes instead of an
  ESP32-C3 ROM sync response. The operator later found IO0/IO9 was not actually
  grounded and shorted it to GND; after that, `write-flash` still returned
  invalid `0xF4`, lower baud `chip-id` attempts at 57600 and 9600 returned no
  data, and a long 115200 `chip-id` window again returned invalid `0xF4`.
  After swapping TX/RX back to the original orientation and pulsing reset with
  IO0/IO9 grounded, both `no-reset write-flash` and `default-reset chip-id`
  returned `No serial data received`, so the original TX/RX orientation appears
  wrong or disconnected. The operator restored the swapped TX/RX orientation and
  grounded IO0/IO9, but reported RST/EN is still held low; this keeps the chip in
  reset and prevents ROM bootloader sync until RST/EN is released high. After
  RST/EN was released, `write-flash` still failed with invalid `0xF4`; a
  `--trace` `chip-id` run showed repeated fixed invalid `0xF4` / `eff7...`
  bytes immediately after each SYNC write rather than any valid ESP32-C3 ROM
  response, suggesting serial echo/crosstalk/wrong header level or unstable
  target power rather than a firmware/offset problem. An 8 second silent 115200
  read returned 0 bytes, so the invalid bytes appear only after esptool writes
  SYNC frames rather than from continuous line noise. A 921600 `chip-id` test
  with `no-reset` returned no data; with `default-reset`, esptool reported
  `Download mode successfully detected, but getting no sync reply: The serial TX
  path seems to be down`, strengthening the hypothesis that boot mode can be
  reached but the ESP32-C3 TX-to-CH340-RX path/header orientation is not working.
Notes: Wi-Fi password is filled only in ignored local secrets; do not record or
  print secret values. Do not OTA overwrite `192.168.10.60` until identity or
  explicit risk acceptance is established. File overlap with the LLM/Voice
  thread is limited to `.agents/progress.md` coordination updates.

### SmartLab LLM Agent and Voice Loop

Status: in-progress
Owner/thread: current Codex thread
Branch: codex/serial-maintenance-console
Goal: Build the first stable SmartLab brain loop for light control, face
  welcome announcements, and local voice conversation without mechanical-arm
  control.
Touched files:
- .agents/progress.md
- docs/architecture/llm-agent.md
- services/llm_agent/smartlab-llm-agent.service
- tools/deploy_llm_agent.py
- tools/tests/test_deploy_llm_agent.py
- rk1126b/wyoming-satellite/smartlab_voice_command_client.py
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
- services/tests/test_llm_agent.py
- services/tests/test_llm_agent_http_api.py
- services/tests/test_rk1126b_voice_command_client.py
- tools/configure_ollama_lan.py
Last update: 2026-06-03 17:05 Asia/Shanghai
Next step: Diagnose why the LLM agent HTTP service is not consistently
  listening on `192.168.10.66:8765`, then add a repo-tracked systemd unit and
  deployment notes for the Qwen/Ollama host.
Blockers: Home Assistant long-lived token is needed before live HA light-control
  tests. `faster-whisper` is not installed on the current workstation, so
  `/api/audio` returns 503 until ASR dependencies are added on the agent host.
  On 2026-06-03, Qwen laptop `192.168.10.66` is reachable again on SSH `22` and
  Ollama `11434`, and Ollama lists `qwen2.5:14b`. The LLM agent service on
  `8765` is not listening consistently and should be deployed or restarted.
Notes: Ollama on `192.168.10.66` was reconfigured over SSH to listen on
  `0.0.0.0:11434`, and `qwen2.5:14b` is reachable from the SmartLab machine.
  `services.llm_agent` deliberately blocks door, arm, and base tools until a
  safety validator exists. Added `services.llm_agent` HTTP `/api/text` and
  `/api/audio` entrypoints plus an RK1126B one-shot `arecord` upload client.
  Verification: `python -m unittest services.tests.test_llm_agent
  services.tests.test_llm_agent_http_api
  services.tests.test_rk1126b_voice_command_client` passed; py_compile passed.
  Do not store host passwords or tokens in this file.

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
