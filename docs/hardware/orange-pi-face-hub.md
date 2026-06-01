# Orange Pi Face Hub

Orange Pi 5 Plus can host the SmartLab face node and Home Assistant together. In this layout:

- Orange Pi WiFi/IP: `192.168.10.55`
- Home Assistant: `http://192.168.10.55:8123`
- Face API: `http://192.168.10.55:5000`
- Face service: `smartlab-face.service`
- Face files: `/opt/smartlab-face`
- Face env: `/etc/smartlab/face.env`

## Camera

The current Orange Pi camera path uses the RK3588 CSI pipeline through GStreamer:

```sh
CAMERA_DEVICE="gst:v4l2src device=/dev/video-camera0 io-mode=4 ! video/x-raw,format=NV12,width=1280,height=720,framerate=5/1 ! videoconvert ! video/x-raw,format=BGR ! appsink drop=true sync=false max-buffers=1"
CAMERA_FPS="5"
CAMERA_ROTATE="270"
```

Check the camera with:

```sh
curl -o /tmp/smartlab-snapshot.jpg http://127.0.0.1:5000/api/snapshot
```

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
http://192.168.10.55:8088/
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
powershell -ExecutionPolicy Bypass -File tools\create_smartlab_web_shortcut.ps1 -Name "SmartLab 控制台" -Url "http://192.168.10.55:8088/"
```

### Announcements And Overrides

Use the Announcements page to edit the default known-person announcement, stranger announcement toggle/text, and per-person override text. The console proxies these changes through the local face API so the face node remains the source of truth for recognition data and person metadata.

### Secret And Data Hygiene

Do not commit face photos, embeddings, cache files, diagnostics exports, or tokens. Keep local/generated files in ignored paths such as `face-review-cache/`, `face-review-exports/`, `web-console-cache/`, and `web-console-diagnostics/`.
