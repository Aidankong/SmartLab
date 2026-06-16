# SmartLab Announcement Text Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add configurable default/person/unknown face-recognition announcement text while keeping RK1126B as the active face/voice node.

**Architecture:** Store global announcement policy in the face data directory, keep per-person text in `faces_meta.json` as `greeting`, and have the face node send a final `spoken_text`/`announce` payload to HA. Expose the settings through face HTTP APIs, `smartlabctl` serial proxy commands, and the Tkinter upper computer.

**Tech Stack:** Python standard library HTTP server, Tkinter, Home Assistant YAML package, unittest.

---

### Task 1: Board Announcement Policy

**Files:**
- Modify: `rk1126b/face-recognition/smartlab_face_node.py`
- Test: `rk1126b/face-recognition/tests/test_smartlab_face_node.py`

- [ ] Add tests for default known text, unknown enable/disable, person greeting persistence, and HTTP get/set endpoints.
- [ ] Implement `FaceAnnouncementConfig`, `FaceStore.set_person_greeting`, and alert payload enrichment.
- [ ] Run `python -m unittest rk1126b.face-recognition.tests.test_smartlab_face_node`.

### Task 2: Serial Proxy Commands

**Files:**
- Modify: `rk1126b/maintenance/smartlabctl.py`
- Test: `rk1126b/maintenance/tests/test_smartlabctl.py`

- [ ] Add parser/proxy tests for `face announcement show`, `face announcement set`, and `face person-announcement set`.
- [ ] Implement commands as local face API calls.
- [ ] Run `python -m unittest rk1126b.maintenance.tests.test_smartlabctl`.

### Task 3: PC Client And GUI

**Files:**
- Modify: `tools/smartlab_face_client.py`
- Modify: `tools/smartlab_serial_gui.py`
- Test: `tools/tests/test_smartlab_face_client.py`
- Test: `tools/tests/test_smartlab_serial_gui.py`

- [ ] Add tests for HTTP/serial announcement clients and GUI command builders.
- [ ] Add announcement controls to the parameters tab and per-person text to face management.
- [ ] Run `python -m unittest tools.tests.test_smartlab_face_client tools.tests.test_smartlab_serial_gui`.

### Task 4: HA Package And Docs

**Files:**
- Modify: `homeassistant/packages/face_recognition.yaml`
- Modify: `homeassistant/tests/test_face_recognition_package.py`
- Modify: `docs/hardware/rk1126b-serial-maintenance.md`

- [ ] Add tests that known TTS uses `spoken_text` and unknown TTS obeys `announce`.
- [ ] Update YAML and docs.
- [ ] Run `python -m unittest homeassistant.tests.test_face_recognition_package`.

### Task 5: Verification And Deployment

**Files:**
- Deploy to RK1126B: `/opt/smartlab-face/smartlab_face_node.py`, `/usr/local/bin/smartlabctl`

- [ ] Run full local unittest and `py_compile`.
- [ ] Deploy board files, restart face service, and verify announcement APIs over HTTP.
- [ ] Commit and push `codex/serial-maintenance-console`.
