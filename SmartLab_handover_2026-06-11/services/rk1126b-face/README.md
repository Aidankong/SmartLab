# RK1126B Face Node

`smartlab_face_node.py` is the Buildroot-friendly face node for the 1126B side.
It uses the Python/OpenCV/NumPy already present on the board and avoids Flask,
requests, apt, and virtualenv requirements. When OpenCV Zoo models are present,
it uses YuNet for face detection and SFace for face embeddings; otherwise it
falls back to cascade detection and a lightweight smoke-test embedding.

## C930e probe

On the board:

```sh
mkdir -p /opt/smartlab-face
cd /opt/smartlab-face
python3 smartlab_face_node.py \
  --camera /dev/video52 \
  --probe \
  --snapshot /tmp/c930e-node.jpg
```

Expected result:

- `frame_shape` is similar to `[480, 640, 3]`.
- `detector_available` is `true` when the cascade XML is present.
- `/tmp/c930e-node.jpg` is written.

For serial-only deployment, `models/lbpcascade_frontalface.xml` is much smaller
than the Haar file and can be copied first:

```sh
python3 smartlab_face_node.py \
  --camera /dev/video52 \
  --cascade /opt/smartlab-face/models/lbpcascade_frontalface.xml \
  --probe \
  --snapshot /tmp/c930e-node.jpg
```

## HTTP API

```sh
python3 smartlab_face_node.py --camera /dev/video52 --host 0.0.0.0 --port 5000
```

Endpoints:

- `GET /api/health` returns camera, detector, and known-face state.
- `GET /api/snapshot` returns the latest JPEG frame.
- `POST /api/recognize` accepts a raw JPEG body or multipart field `image`.
- `POST /api/register?name=<name>&greeting=<text>` registers the first detected face.

The current recognizer is a bootstrap grayscale embedding so the end-to-end
node can run before the SFace model is copied. Use the OpenCV Zoo SFace model
before treating identity matches as meaningful.

## Optional OpenCV Zoo models

Copy these files to `/opt/smartlab-face/models/` to enable the better backend:

- `face_detection_yunet_2023mar.onnx`
- `face_recognition_sface_2021dec.onnx`

With those files present, `/api/health` should report:

- `detector.backend = opencv_yunet`
- `recognizer_backend = opencv_sface`
