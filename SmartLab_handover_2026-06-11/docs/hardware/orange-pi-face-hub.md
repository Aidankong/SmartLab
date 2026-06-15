# Orange Pi Face Hub

Orange Pi 5 Plus hosts the SmartLab Web Console and Home Assistant. The live
door camera, microphone, speaker, and active face API now run on the RK1126B, so
the Orange Pi console proxies face-management calls to the RK1126B.

- Orange Pi WiFi/IP: `192.168.50.55`
- Home Assistant: `http://192.168.50.55:8123`
- Web Console: `http://192.168.50.55:8088`
- Home Assistant: `http://192.168.50.55:8123`
- Active Face API: `http://192.168.50.50:5000`
- Active face service files on RK1126B: `/opt/smartlab-face`
- Active face env on RK1126B: `/etc/smartlab/face.env`
- Orange Pi Web Console env: `/etc/smartlab/web-console.env`

## Current Face Routing

`/etc/smartlab/web-console.env` on the Orange Pi should include:

```sh
SMARTLAB_FACE_API=http://192.168.50.50:5000
```

In this mode the browser still talks only to the Orange Pi Web Console. The
console then reads face health, people, events, thumbnails, full images,
annotation actions, and announcement config from the RK1126B face API.

Expected checks:

```sh
curl http://192.168.50.50:5000/api/health
curl -o /tmp/rk1126b-face-snapshot.jpg http://192.168.50.50:5000/api/snapshot
curl http://192.168.50.50:5000/api/camera/config
curl http://192.168.50.55:8088/api/console/health
curl http://192.168.50.55:8088/api/console/camera/config
curl 'http://192.168.50.55:8088/api/console/faces/events?status=all&limit=5'
```

`/api/console/health` should show `face.api_base` as
`http://192.168.50.50:5000`, `face.camera_device` as `/dev/video52`, and
`face.recognizer_backend` as `opencv_sface`.

The Web Console live-camera modal has rotation controls for `0`, `90`, `180`,
and `270` degrees plus a recommended `90` degree action for the current
repositioned camera. The console persists the chosen value to RK1126B
`/etc/smartlab/face.env` as `CAMERA_ROTATE`, then applies it to the running
face process immediately:

```sh
curl -X POST http://192.168.50.55:8088/api/console/camera/config \
  -H 'Content-Type: application/json' \
  -d '{"rotate":90}'
```

If `SMARTLAB_CONSOLE_ADMIN_TOKEN` is configured on the Orange Pi, include the
same value as `X-SmartLab-Admin-Token` when changing rotation remotely.

## Low-Latency Face ROI

The RK1126B face node supports ROI-first detection to reduce full-frame scans on
the portrait door camera. It tries a recent successful face region first, then
an optional static doorway ROI, then falls back to the full frame so a bad ROI
does not permanently hide faces.

Recommended current doorway settings in `/etc/smartlab/face.env`:

```sh
FACE_ROI_ENABLED="1"
FACE_ROI_BOX="0.14,0.43,0.67,0.90"
FACE_ROI_HISTORY_FRAMES="6"
FACE_ROI_EXPAND_SCALE="2.4"
FACE_ROI_DETECTOR_WIDTH="360"
FACE_ROI_DETECTOR_HEIGHT="480"
```

`FACE_ROI_BOX` is normalized as `x1,y1,x2,y2` against the rotated camera image.
For the current `CAMERA_ROTATE="90"` portrait frame, the value above covers the
doorway/person-standing area first, while retaining full-frame fallback for
manual uploads or unexpected positions. The ROI detector input is intentionally
smaller than the full-frame detector input, so the common doorway path runs less
work while the full-frame fallback keeps coverage.

## Orange Pi CSI Camera Notes

The older Orange Pi CSI camera path used the RK3588 CSI pipeline through
GStreamer:

```sh
CAMERA_DEVICE="gst:v4l2src device=/dev/video-camera0 io-mode=4 ! video/x-raw,format=NV12,width=1280,height=720,framerate=5/1 ! videoconvert ! video/x-raw,format=BGR ! appsink drop=true sync=false max-buffers=1"
CAMERA_FPS="5"
CAMERA_ROTATE="270"
```

If the CSI camera is re-enabled later, check it with:

```sh
curl -o /tmp/smartlab-snapshot.jpg http://127.0.0.1:5000/api/snapshot
```

During the 2026-06-04 debug pass, the Orange Pi CSI path reported inactive
sensor/media-link errors, so it should not be treated as the active face camera
until `/api/snapshot` works again.

`/api/snapshot` and face event `thumb`/`image` responses include a visual timestamp overlay. The stored crop/thumb files and embeddings remain clean so manual labeling does not train on timestamp text.

## Service Checks

```sh
systemctl status smartlab-face --no-pager
journalctl -u smartlab-face -n 80 --no-pager
curl http://127.0.0.1:5000/api/health
curl 'http://127.0.0.1:5000/api/faces/events?status=all&limit=5'
```

## Current Migration State

Orange Pi currently runs the face API, can capture snapshots, and has the OpenCV Zoo YuNet/SFace models installed:

```text
/opt/smartlab-face/models/face_detection_yunet_2023mar.onnx
/opt/smartlab-face/models/face_recognition_sface_2021dec.onnx
```

On the current Ubuntu/OpenCV 4.5.4 image, YuNet loads but fails during runtime DNN inference. The face node keeps YuNet as the preferred detector, preloads the Haar cascade as a fallback, and automatically switches to `opencv_cascade` if YuNet fails. SFace still runs, but cascade detections do not provide landmarks, so first-pass matching uses the grayscale embedding fallback until OpenCV/YuNet is upgraded.

The remaining migration item is the private face database. After RK1126B is reachable again, copy these paths:

```sh
/opt/smartlab-face/data/known_faces/
/opt/smartlab-face/data/announcement_config.json
```

Restart after copying:

```sh
systemctl restart smartlab-face
```

Do not commit face photos, embeddings, or local event exports to Git.

## SmartLab Web Console

The SmartLab Web Console is the primary daily UI for Orange Pi health checks, face review, announcement text, device restart actions, and diagnostics. Use serial or the older upper-computer tools only as recovery paths when WiFi, SSH, or the web service is unavailable.

Default LAN URL:

```text
http://192.168.50.55:8088/
```

Default local upstreams on the Orange Pi:

- Home Assistant: `http://127.0.0.1:8123`
- Face API: `http://127.0.0.1:5000`
- Announcement config path: `/etc/smartlab/announcements.json`
- Camera target rate: `5 FPS`

### Deployment Layout

Install the console under `/opt/smartlab-web-console` and keep writable runtime configuration under `/etc/smartlab`:

```sh
sudo mkdir -p /opt/smartlab-web-console/static /etc/smartlab
sudo cp orange-pi/web-console/smartlab_web_console.py /opt/smartlab-web-console/
sudo cp orange-pi/web-console/static/index.html /opt/smartlab-web-console/static/
sudo cp orange-pi/web-console/static/styles.css /opt/smartlab-web-console/static/
sudo cp orange-pi/web-console/static/app.js /opt/smartlab-web-console/static/
sudo cp orange-pi/web-console/smartlab-web-console.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now smartlab-web-console.service
```

The service file sets these safe defaults:

```text
SMARTLAB_CONSOLE_HOST=0.0.0.0
SMARTLAB_CONSOLE_PORT=8088
SMARTLAB_FACE_API=http://127.0.0.1:5000
SMARTLAB_HA_BASE=http://127.0.0.1:8123
SMARTLAB_ANNOUNCEMENTS_CONFIG=/etc/smartlab/announcements.json
```

### Service Management

```sh
sudo systemctl status smartlab-web-console --no-pager
sudo systemctl restart smartlab-web-console
journalctl -u smartlab-web-console -n 100 --no-pager
curl http://127.0.0.1:8088/api/console/health
```

The web console can request a face service restart, schedule its own restart, save or preview announcements, and apply face annotation queues. Face review actions include assigning events to people, keeping unknown events, soft-deleting events, and marking false positives/non-face detections without adding samples. Loopback requests are allowed for maintenance actions. Requests from other LAN clients require an admin token when one is configured.

### Optional Admin Token

Do not put real tokens in Git or in the systemd unit. To require a token for remote maintenance actions, create `/etc/smartlab/web-console.env` on the Orange Pi:

```sh
sudo install -d -m 0750 /etc/smartlab
sudo sh -c 'umask 077; printf "%s\n" "SMARTLAB_CONSOLE_ADMIN_TOKEN=replace-with-local-token" > /etc/smartlab/web-console.env'
sudo systemctl restart smartlab-web-console
```

The browser UI has a shared session-only admin token field for face annotation applies, announcement saves and previews, and service restarts. It is not stored in local storage.

### Windows Desktop Shortcut

Create or update a normal user desktop shortcut without admin rights:

```powershell
powershell -ExecutionPolicy Bypass -File tools\create_smartlab_web_shortcut.ps1
powershell -ExecutionPolicy Bypass -File tools\create_smartlab_web_shortcut.ps1 -Name "SmartLab 控制台" -Url "http://192.168.50.55:8088/"
```

### Announcements And Overrides

Use the Announcements page to edit the default known-person announcement, stranger announcement toggle/text, and per-person override text. The console proxies these changes through the local face API so the face node remains the source of truth for recognition data and person metadata.

### Secret And Data Hygiene

Do not commit face photos, embeddings, cache files, diagnostics exports, or tokens. Keep local/generated files in ignored paths such as `face-review-cache/`, `face-review-exports/`, `web-console-cache/`, and `web-console-diagnostics/`.
