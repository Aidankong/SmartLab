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

### SmartLab Web Console Deployment

Status: in-progress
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
Last update: 2026-06-02 Asia/Shanghai
Next step: Create or update the GitHub PR now that `gh` is logged in, then
  mark this entry done with the PR URL.
Blockers: none
Notes: Orange Pi deployment at `http://192.168.10.55:8088/` is active.
  Remote face annotation writes, announcement saves, preview announcements, and
  service restarts require the session-only admin token unless called from
  loopback. Home Assistant still reports `401 Unauthorized` in console health
  until an HA token is configured. Coordination overlap with other active
  threads is limited to `.agents/progress.md`.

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
- docs/hardware/esphome-lab-light-switch.md
- homeassistant/tests/test_lab_light_automations.py
- tools/deploy_lab_light_esphome.py
- tools/tests/test_deploy_lab_light_esphome.py
Last update: 2026-06-02 16:00 Asia/Shanghai
Next step: Retry COM5 flashing now that the user confirmed IO0 is wired to the
  ESP downloader; if COM5 still has no ROM bootloader response, inspect the
  downloader wiring/control-line behavior before OTA touching `192.168.10.60`.
Blockers: COM5/CH340 is visible but ESP32-C3 ROM bootloader has not responded;
  `192.168.10.60` has ESPHome-like ports open but device identity is not proven.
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
- services/__init__.py
- services/llm_agent/__init__.py
- services/llm_agent/__main__.py
- services/llm_agent/README.md
- services/llm_agent/agent.py
- services/llm_agent/config.py
- services/llm_agent/ha_client.py
- services/llm_agent/llm_client.py
- services/llm_agent/mqtt_tts.py
- services/tests/test_llm_agent.py
- tools/configure_ollama_lan.py
Last update: 2026-06-02 Asia/Shanghai
Next step: Connect RK1126B microphone capture to ASR/transcript delivery, then
  feed transcripts into `services.llm_agent` and return replies through
  `smartlab/alerts/tts`.
Blockers: Home Assistant long-lived token is needed before live HA light-control
  tests; RK1126B audio capture-to-ASR transport is not implemented in the
  SmartLab main tree yet.
Notes: Ollama on `192.168.10.66` was reconfigured over SSH to listen on
  `0.0.0.0:11434`, and `qwen2.5:14b` is reachable from the SmartLab machine.
  `services.llm_agent` deliberately blocks door, arm, and base tools until a
  safety validator exists. Do not store host passwords or tokens in this file.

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

No completed thread records yet.
