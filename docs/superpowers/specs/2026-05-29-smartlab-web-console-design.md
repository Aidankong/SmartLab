# SmartLab Web Console Design

Date: 2026-05-29
Status: Written for user review

## Summary

SmartLab should move from a Windows-first Tkinter maintenance console to an Orange Pi hosted Web console. The Web console becomes the daily operation surface for health checks, face review, people management, announcement text, and low-frequency device maintenance. The existing serial tools remain as an emergency recovery path when WiFi, IP configuration, or the Web service is unavailable.

The first version focuses on the user's selected priorities:

- Daily operation status: open one page and know whether Orange Pi, Home Assistant, face recognition, camera, and audio announcement are healthy.
- Face management: review known, unknown, ignored, deleted, and false-positive face events; assign events to people; create people; manage samples; and tune announcement text.

## Goals

- Run the primary control UI on Orange Pi so it can be opened from any computer or phone on the same LAN.
- Make the first screen a practical system dashboard, not a marketing or landing page.
- Make face review fast enough for repeated daily use: clear event list, image preview, person actions, sample counts, and pending changes.
- Support default announcement text, per-person announcement text, and a stranger-announcement toggle.
- Keep serial maintenance available for rescue operations without making it the normal workflow.
- Avoid committing face photos, embeddings, WiFi passwords, Home Assistant credentials, or local caches to Git.

## Non-Goals

- No Electron, desktop WebView shell, or heavy GUI framework in the first version.
- No model training pipeline in this version. Face quality improves through better event cleanup, multi-sample people records, false-positive handling, and clearer review tools.
- No WAN exposure or remote access design. The first version is LAN-only.
- No full firmware upgrade, file upload/download manager, or Home Assistant administration console.
- No repo-wide rename of the existing `rk1126b` paths during this UI change. Orange Pi behavior can be layered on top first, then cleaned up in a separate migration.

## Product Direction

The Web console is the main control surface. A desktop shortcut can simply open the console URL, for example `http://192.168.10.55:8080`. The old Tkinter console stays available as a temporary helper, but new UI work should target the Web console unless a task is specifically about serial recovery.

Serial recovery remains important, but it should be mentally separate from daily control:

- Web console: daily health, face review, people management, announcement text, diagnostics.
- Serial CLI: recover WiFi/IP, restart core services, export diagnostics when the network path is broken.
- Tkinter console: legacy bridge until the Web console covers the same useful workflows.

## Information Architecture

The console uses a restrained operational layout:

- Top status bar: SmartLab name, Orange Pi address, connection state, last refresh time, and critical alerts.
- Primary navigation: Overview, Faces, Announcements, Device, Diagnostics.
- Content region: dense but readable tables, status panels, and tool controls. Avoid nested cards and decorative layouts.

### Overview

The overview page answers "is the lab healthy right now?"

It shows:

- Orange Pi online state, IP, uptime, CPU, memory, disk, and WiFi signal when available.
- Home Assistant availability at `:8123`.
- Face service health at `:5000`, known people, known samples, total events, unknown events, and detector backend.
- Camera state, selected camera mode, configured FPS, and last snapshot timestamp.
- Audio announcement state, output device, default announcement setting, stranger announcement setting, and last announcement result when known.
- Recent face events with time, status, person, confidence, and a small thumbnail.
- Clear recovery hints when a dependency is unavailable.

### Faces

The faces page is the main workbench.

Left side:

- Segmented filters: Unknown, Known, Ignored, Deleted, All.
- Event list with stable row height: thumbnail, event time, status badge, matched person, confidence, and quality when available.
- Search or quick filter by person name when event count grows.

Center:

- Selected event preview with timestamped image.
- Face crop and full image toggle.
- Event metadata: ID, time, status, person, score, detector backend, and quality notes.

Right side:

- Person selector for assigning to an existing person.
- New person input for creating a person from the selected event.
- Actions: assign existing, create person, reassign, keep unknown, mark false positive, soft delete.
- People summary: name, sample count, last updated time, and announcement override state.

Bottom:

- Pending annotation queue.
- Apply all, undo selected, clear queue.
- Partial failure handling: successful items leave the queue; failed items remain with their error message.

### Announcements

Announcements can be integrated into the Faces page and also exposed as a focused page.

It supports:

- Default known-person announcement text.
- Per-person announcement override text.
- Stranger announcement enable/disable toggle.
- Stranger announcement text when enabled.
- Preview action that asks the Orange Pi audio path to speak a sample phrase.
- Save action that updates the same configuration used by the face service.

The UI should reserve enough speech timing so short Chinese phrases are not clipped at the beginning. The text controls should make it obvious when a person uses the default text versus a custom override.

### Device

The device page collects low-frequency maintenance operations:

- Network status and current static IP.
- Camera mode and FPS, defaulting to 5 FPS for the current camera pipeline.
- Service controls for face recognition, announcement/audio path, and Web console.
- Audio output summary and quick test.
- Links to Home Assistant and face API health.

Dangerous operations, such as changing WiFi over the current WiFi connection or restarting critical services, require explicit confirmation and show expected recovery steps.

### Diagnostics

Diagnostics provides:

- One-click health refresh.
- Downloadable or copyable diagnostic summary with secrets redacted.
- Recent service logs with passwords, tokens, and credentials removed.
- Clear distinction between Web reachable, face API reachable, Home Assistant reachable, and serial-only recovery needed.

## Architecture

The first version uses a lightweight Python standard-library Web service on Orange Pi plus static HTML, CSS, and JavaScript. It should not require Flask, Node.js, Electron, or a frontend build step.

Recommended layout:

- `orange-pi/web-console/smartlab_web_console.py`: HTTP service, API aggregation, static file serving.
- `orange-pi/web-console/static/index.html`: Web shell.
- `orange-pi/web-console/static/styles.css`: restrained operational UI styling.
- `orange-pi/web-console/static/app.js`: client-side state, fetch calls, event rendering, and form handling.
- `orange-pi/web-console/smartlab-web-console.service`: systemd unit.
- `docs/hardware/orange-pi-face-hub.md`: deployment and operations notes.

The service runs on Orange Pi, listens on LAN port `8080`, and talks to local services through loopback whenever possible:

- Face API: `http://127.0.0.1:5000`
- Home Assistant: `http://127.0.0.1:8123`
- Local system status: `ip`, `df`, `free`, service status, and existing SmartLab config files.

The browser talks only to the Web console origin. The Web console proxies or aggregates local service data, avoiding browser-side CORS and keeping service details in one place.

## Console API

The Web console owns a small `/api/console/*` API. It can reuse existing face API routes internally, but the browser should call the console API so UI behavior stays stable if backend details change.

Initial endpoints:

- `GET /api/console/health`: overview health summary.
- `GET /api/console/faces/events?status=<unknown|known|ignored|deleted|all>&limit=50`: face events summary.
- `GET /api/console/faces/events/<event_id>/thumb`: thumbnail image.
- `GET /api/console/faces/events/<event_id>/image`: timestamped event image.
- `GET /api/console/faces/people`: people and sample summary.
- `POST /api/console/faces/annotations/preview`: validate annotation queue.
- `POST /api/console/faces/annotations/apply`: apply queued annotations.
- `GET /api/console/announcements`: default, stranger, and per-person announcement settings.
- `POST /api/console/announcements`: save announcement settings.
- `POST /api/console/announcements/preview`: speak a test phrase.
- `POST /api/console/services/<name>/restart`: restart a known SmartLab service.
- `GET /api/console/diagnostics`: redacted diagnostic summary.

All JSON responses are single objects. Errors use a consistent shape:

```json
{
  "ok": false,
  "error": "human-readable message",
  "code": "stable_error_code"
}
```

## Data Handling

The Web console reads and writes through existing SmartLab data files and APIs:

- Face events stay under `/opt/smartlab-face/data/face_events`.
- Known people and samples stay under `/opt/smartlab-face/data/known_faces`.
- Announcement settings use `/etc/smartlab/announcements.json`.
- Local browser cache can store UI preferences such as the selected tab or filter, but not credentials, face images, embeddings, or passwords.

Face photos, thumbnails, embeddings, local review caches, and diagnostic exports must remain ignored by Git.

Initial announcement config schema:

```json
{
  "schema_version": 1,
  "default_known_text": "欢迎回来",
  "stranger_enabled": false,
  "stranger_text": "检测到陌生人",
  "people": {
    "Aidan": {
      "enabled": true,
      "text": "欢迎回来"
    }
  }
}
```

## Visual Design Requirements

- Use Chinese labels by default.
- Use a quiet, work-focused interface: compact spacing, clear grouping, readable tables, and modest color.
- Use badges for state, icon buttons where they clarify repeated actions, and text buttons for destructive or high-consequence actions.
- Make the primary action obvious on each page.
- Avoid hero sections, decorative gradients, nested cards, and oversized typography.
- Keep rows, thumbnails, and controls dimensionally stable so loading states do not shift the layout.
- Ensure text does not overflow buttons or status badges on desktop or mobile widths.
- Provide useful empty, loading, disconnected, and error states.

## Error Handling

The console should degrade clearly:

- If the face API is unavailable, Overview shows the face service as down and offers service restart.
- If Home Assistant is unavailable, Overview marks only HA as down and keeps face management usable.
- If image loading fails, the event row remains selectable and the metadata still renders.
- If applying annotations partially fails, successful changes are removed from the queue and failures remain.
- If saving announcement settings fails, the previous effective settings remain visible.
- If the Web console itself is unreachable, the documented fallback is serial recovery.

## Security and Privacy

- First version is LAN-only and must not expose a remote access tunnel.
- Do not render or log WiFi passwords, Home Assistant passwords, tokens, or secrets.
- Redact secrets from diagnostics and exception text.
- Do not persist browser-side credentials.
- Use explicit confirmation for service restart, network changes, and destructive face-event actions.
- Soft delete face events in the first version; do not physically remove image or embedding files from the UI.

## Testing Strategy

Local tests:

- Unit-test the Web console API response builders and error shapes.
- Unit-test health aggregation with mocked face API, Home Assistant, and local command output.
- Unit-test annotation queue apply behavior, including partial failures.
- Unit-test announcement config load, save, redaction, defaults, and per-person overrides.
- Run Python compile checks for new backend files.

Browser verification:

- Open the Web console in the in-app browser.
- Verify desktop and mobile viewport layouts.
- Verify Overview renders healthy, degraded, and disconnected states.
- Verify Faces renders event rows, image preview, queue actions, and partial failure messages without layout overlap.
- Verify Announcements can edit default text, per-person text, stranger toggle, and preview state.

Orange Pi acceptance:

- Deploy the Web console service and open it from a LAN computer.
- Confirm Overview shows Orange Pi, HA, face service, camera 5 FPS, audio path, and recent events.
- Confirm a known face event and an unknown face event appear with timestamped images.
- Assign an unknown event to an existing person and confirm sample count increases.
- Create a new person from an unknown event.
- Change a per-person announcement and confirm the next recognition uses it.
- Disable stranger announcement and confirm unknown events do not speak.
- Restart face service from Device and confirm the console recovers.
- Confirm serial recovery documentation still works when WiFi/Web is unavailable.

## Rollout Plan

1. Add the Web console service and static UI behind port `8080`.
2. Ship Overview and Diagnostics first so deployment health is visible.
3. Add Faces workbench using the existing face API and event store.
4. Add Announcements editing and preview.
5. Add Device maintenance controls with conservative confirmations.
6. Create or update the desktop shortcut to open the Web console URL.
7. Leave Tkinter available during the transition, then stop extending it once the Web console covers daily operations.

## Open Decisions Resolved

- Primary UI: Web console on Orange Pi.
- First priority: daily operation status plus face management.
- UI technology: lightweight Python service with static HTML/CSS/JS, no Electron and no heavy frontend framework for version one.
- Emergency path: keep serial CLI; do not depend on Tkinter for recovery.
- Default deployment target: Orange Pi at the current LAN address, with the URL configurable in docs and shortcut creation.
