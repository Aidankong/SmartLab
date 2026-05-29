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
