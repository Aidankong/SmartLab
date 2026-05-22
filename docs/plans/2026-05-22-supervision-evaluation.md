# Roboflow Supervision 评估

## 结论

`supervision` 对 SmartLab 有帮助，但不应该作为人脸识别核心模型库。它更适合做视觉应用的工程层：检测结果标准化、画框标注、区域过滤、目标跟踪、计数、陌生访客截图和后期数据整理。

当前建议：
- RK1126B 生产链路先保持轻量：OpenCV + RKNN 模型 + 最小后处理。
- Ubuntu 或开发阶段可以引入 `supervision`，用于调试画面、区域判断、访客截图标注、数据集整理。
- 等人脸识别链路稳定后，再评估是否把 `supervision` 的 `Detections`、`PolygonZone`、`ByteTrack` 等能力下沉到 RK1126B。

## 适合 SmartLab 的能力

### 1. 门口区域过滤

可以定义“门口检测区域”，只处理区域内的人脸或人员，避免走廊远处路过的人触发播报。

适用阶段：C930e 固定安装后。

### 2. 访客轨迹和去重

同一个人站在门口时，摄像头会连续识别多帧。`supervision` 的 tracker 可以帮助把连续帧归并成同一个目标，减少重复播报。

适用阶段：人脸识别稳定后。

### 3. 调试画面叠加

可以在保存的陌生人截图上画检测框、置信度、区域边界、时间戳，方便后期确认误报。

适用阶段：陌生人记录和后期标注工具。

### 4. 数据集整理

后续如果要训练“人员/门口/安全帽/访客”等检测模型，`supervision` 能读写 YOLO、COCO、Pascal VOC 等格式，方便整理本地数据。

适用阶段：二期扩展。

## 不适合它负责的部分

- 不负责人脸识别模型本身。成员识别仍需要人脸检测模型 + embedding 模型 + 向量比对。
- 不负责 RK1126B NPU 推理。NPU 仍走 RKNN/RKNNLite。
- 不直接控制 HA、Zigbee、门禁或语音。
- 不保证轻量。它依赖 OpenCV、SciPy、Matplotlib 等，在 RK1126B 这种嵌入式板上需要谨慎安装。

## 推荐落地方式

### 阶段 A：先不用

先把当前链路跑通：

```text
C930e -> RK1126B OpenCV/RKNN -> HA webhook -> Piper 播报
```

这个阶段不要引入额外库，减少变量。

### 阶段 B：开发机使用

在 Ubuntu 上给工具脚本加 `supervision`，用于：
- 离线打开陌生人截图并画框。
- 统计误报样本。
- 整理后续训练数据。

### 阶段 C：RK1126B 试点

如果 RK1126B 的 Python 环境能稳定安装 `supervision`，可以只用轻量功能：
- `sv.Detections`
- `sv.BoxAnnotator`
- `sv.PolygonZone`
- `sv.ByteTrack`

不要在 RK1126B 上使用 Roboflow Inference 云接口，也不要让它替代 RKNN 推理。

## 是否依赖联网

`supervision` 本体是开源 Python 库，可以本地离线使用。只有使用 Roboflow Inference、Roboflow 云端数据集下载等功能时才需要 API Key 和联网。SmartLab 方案不需要这些云端能力。

## 对当前代码的影响

短期不改 `rk1126b/face-recognition/app.py`。先在后续工具脚本中引入更合适：

- `tools/annotate_unknown.py`
- 后续新增 `tools/review_unknown_visitors.py`
- 后续新增 `tools/export_face_dataset.py`

这样不会影响现场实时识别链路。
