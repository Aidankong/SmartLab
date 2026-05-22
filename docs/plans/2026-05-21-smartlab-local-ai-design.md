# SmartLab 本地离线智能实验室 实施计划

> 状态：历史方案。当前已切换为 Ubuntu 中枢 + RK1126B 边缘节点 + Zigbee/ZHA 方案，请以 `docs/plans/2026-05-22-smartlab-rollout-plan.md` 为准。

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 基于 Orange Pi 5 搭建全本地离线智能实验室系统，实现声控灯光/空调、人脸识别门禁考勤、陌生人语音报警。

**Architecture:** Orange Pi 5 作为中枢运行 Home Assistant + 本地 AI 服务（Whisper 语音识别、InsightFace 人脸识别）。灯光和空调通过 Tuya 智能面板替换原有开关/温控器，通过 LocalTuya 集成局域网接入 HA。唯一的 ESP32-S3 用于语音拾音和播报。摄像头通过 RTSP 接入人脸识别服务。所有数据处理和推理均在局域网内完成，无需联网。

**Tech Stack:** Home Assistant / LocalTuya / Whisper.cpp / InsightFace / MQTT / Docker / ESP32-S3 / ESPHome

**需求确认:**
- 中枢硬件: Orange Pi 5（已有）
- 设备现状: 已有灯和中央空调，用 Tuya 智能面板替换原开关/温控器
- 人脸识别: 成员识别+个性化欢迎语，陌生人记录+后期标注
- 报警方式: 本地语音播报（通过喇叭）

---

## 系统架构

```
                        ┌─────────────────────┐
                        │   路由器 (WiFi)      │
                        │   192.168.1.1       │
                        └──────┬──────────────┘
                               │
               ┌───────────────┼───────────────────┐
               │               │                   │
    ┌──────────┴──────┐  ┌────┴──────┐   ┌────────┴──────┐
    │ Orange Pi 5     │  │ RTSP      │   │ 管理员手机    │
    │ 192.168.1.100   │  │ 摄像头    │   │ (HA App)      │
    │ HA + AI 服务    │  │ .200      │   │               │
    └────┬───┬───┬────┘  └───────────┘   └───────────────┘
         │   │   │  LocalTuya (局域网)
         │   │   │
    ┌────┘   │   └──────────────┐
    │        │                  │
┌───┴────┐ ┌─┴──────────┐ ┌───┴──────────┐
│ESP32-S3│ │Tuya 智能面板│ │Tuya 智能温控 │
│语音终端│ │灯光开关     │ │空调面板      │
│麦克风  │ │(替换原开关) │ │(替换原面板)  │
│+喇叭   │ │             │ │              │
│.103    │ │             │ │              │
└────────┘ └─────────────┘ └──────────────┘
```

---

## 阶段一：基础架构搭建（Day 1-2）

### Task 1: Orange Pi 5 系统初始化

**Files:**
- Create: `docs/hardware/orange-pi5-setup.md`

**Step 1: 安装操作系统**

下载并刷入 Armbian（Debian-based，对 Docker 和 HA 支持最好）：

```bash
# 下载 Armbian for Orange Pi 5
# https://www.armbian.com/orange-pi-5/

# 使用 balenaEtcher 或 dd 刷入 SD 卡 / eMMC
sudo dd if=Armbian_*.img of=/dev/sdX bs=4M status=progress
sync
```

**Step 2: 首次启动配置**

```bash
# SSH 登录（默认 root/1234）
ssh root@<orange-pi-ip>

# 修改密码、创建用户
passwd
adduser smartlab
usermod -aG sudo smartlab

# 更新系统
sudo apt update && sudo apt upgrade -y

# 配置固定 IP
sudo nmcli con mod "Wired connection 1" ipv4.addresses 192.168.1.100/24
sudo nmcli con mod "Wired connection 1" ipv4.gateway 192.168.1.1
sudo nmcli con mod "Wired connection 1" ipv4.dns "192.168.1.1"
sudo nmcli con up "Wired connection 1"
```

**Step 3: 安装 Docker 和 Docker Compose**

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker smartlab
# 重新登录生效

# 验证
docker --version
docker compose version
```

**Step 4: Commit**

```bash
git add docs/hardware/orange-pi5-setup.md
git commit -m "docs: add Orange Pi 5 setup guide"
```

---

### Task 2: 部署 Home Assistant 容器

**Files:**
- Create: `docker-compose.yml`
- Create: `homeassistant/configuration.yaml`
- Create: `mosquitto/config/mosquitto.conf`

**Step 1: 编写 docker-compose.yml**

```yaml
version: "3.8"

services:
  homeassistant:
    container_name: homeassistant
    image: "ghcr.io/home-assistant/home-assistant:stable"
    volumes:
      - ./homeassistant:/config
      - /etc/localtime:/etc/localtime:ro
      - /run/dbus:/run/dbus:ro
    restart: unless-stopped
    privileged: true
    network_mode: host

  mqtt:
    container_name: mqtt
    image: eclipse-mosquitto:2
    volumes:
      - ./mosquitto/config:/mosquitto/config
      - ./mosquitto/data:/mosquitto/data
      - ./mosquitto/log:/mosquitto/log
    ports:
      - "1883:1883"
    restart: unless-stopped
    environment:
      - TZ=Asia/Shanghai

  wyoming-whisper:
    container_name: wyoming-whisper
    image: rhasspy/wyoming-whisper
    ports:
      - "10300:10300"
    restart: unless-stopped
    volumes:
      - ./whisper-data:/data
    command: --model base --language zh --beam-size 5

  wyoming-openwakeword:
    container_name: wyoming-openwakeword
    image: rhasspy/wyoming-openwakeword
    ports:
      - "10400:10400"
    restart: unless-stopped

  wyoming-piper:
    container_name: wyoming-piper
    image: rhasspy/wyoming-piper
    ports:
      - "10200:10200"
    restart: unless-stopped
    volumes:
      - ./piper-data:/data
    command: --voice zh_CN-huayan-medium
```

**Step 2: 创建 MQTT 配置**

```bash
mkdir -p mosquitto/config mosquitto/data mosquitto/log

cat > mosquitto/config/mosquitto.conf << 'EOF'
listener 1883
allow_anonymous true
persistence true
persistence_location /mosquitto/data/
log_dest file /mosquitto/log/mosquitto.log
EOF
```

**Step 3: 创建 HA 初始配置**

```yaml
# homeassistant/configuration.yaml

default_config:

mqtt:

assist_pipeline:

# 自动化
automation: !include automations.yaml
script: !include scripts.yaml

# Packages（人脸识别自动化）
packages: !include_dir_named packages
```

**Step 4: 启动服务**

```bash
docker compose up -d

# 验证
docker compose ps
# 访问 http://192.168.1.100:8123 完成 HA 初始设置
```

**Step 5: 在 HA 中配置语音 Pipeline**

进入 HA 界面操作：
1. Settings > Voice Assistants > Add Pipeline
2. 名称: SmartLab Assistant
3. Conversation agent: Home Assistant
4. Speech-to-Text: Whisper (wyoming)
5. Text-to-Speech: Piper (wyoming)
6. Wake word: hey_jarvis 或自定义 "小智小智"

**Step 6: Commit**

```bash
git add docker-compose.yml homeassistant/ mosquitto/
git commit -m "feat: add Home Assistant + MQTT + voice services docker compose"
```

---

### Task 3: 部署人脸识别服务

**Files:**
- Create: `face-recognition/Dockerfile`
- Create: `face-recognition/app.py`
- Create: `face-recognition/requirements.txt`
- Create: `face-recognition/config.py`

**Step 1: 编写人脸识别服务 Dockerfile**

```dockerfile
FROM python:3.11-slim

RUN apt-get update && apt-get install -y \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
EXPOSE 5000
CMD ["python", "app.py"]
```

**Step 2: 编写 requirements.txt**

```
insightface==0.7.3
onnxruntime==1.17.0
opencv-python-headless==4.9.0.80
flask==3.0.2
numpy==1.26.4
Pillow==10.2.0
```

**Step 3: 编写人脸识别主服务**

```python
# face-recognition/app.py
import os
import json
import logging
from datetime import datetime
from flask import Flask, request, jsonify
import cv2
import numpy as np
from insightface.app import FaceAnalysis
from config import *

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("FaceRecognition")

face_app = FaceAnalysis(name="buffalo_l", root=MODEL_DIR)
face_app.prepare(ctx_id=0, det_size=(640, 640))

known_faces = {}
unknown_log_dir = os.path.join(DATA_DIR, "unknown_visitors")
os.makedirs(unknown_log_dir, exist_ok=True)


def load_known_faces():
    faces_dir = os.path.join(DATA_DIR, "known_faces")
    os.makedirs(faces_dir, exist_ok=True)
    meta_path = os.path.join(faces_dir, "faces_meta.json")

    if os.path.exists(meta_path):
        with open(meta_path, "r") as f:
            meta = json.load(f)
        for name, info in meta.items():
            embedding = np.load(info["embedding_file"])
            known_faces[name] = {
                "embedding": embedding,
                "greeting": info.get("greeting", f"欢迎 {name}"),
            }
        logger.info(f"Loaded {len(known_faces)} known faces")


def cosine_similarity(a, b):
    return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))


@app.route("/api/recognize", methods=["POST"])
def recognize():
    file = request.files.get("image")
    if not file:
        return jsonify({"error": "no image"}), 400

    img_array = np.frombuffer(file.read(), np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)

    faces = face_app.get(img)
    if not faces:
        return jsonify({"faces": [], "recognized": []})

    results = []
    for face in faces:
        embedding = face.embedding
        best_match = None
        best_score = -1

        for name, data in known_faces.items():
            score = cosine_similarity(embedding, data["embedding"])
            if score > best_score:
                best_score = score
                best_match = name

        if best_score > SIMILARITY_THRESHOLD and best_match:
            results.append({
                "name": best_match,
                "confidence": float(best_score),
                "greeting": known_faces[best_match]["greeting"],
                "is_known": True,
            })
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            face_img = img[
                max(0, int(face.bbox[1])):int(face.bbox[3]),
                max(0, int(face.bbox[0])):int(face.bbox[2]),
            ]
            save_path = os.path.join(unknown_log_dir, f"{timestamp}.jpg")
            cv2.imwrite(save_path, face_img)
            results.append({
                "name": "unknown",
                "confidence": float(best_score),
                "is_known": False,
                "photo_saved": save_path,
            })

    return jsonify({"faces": len(faces), "recognized": results})


@app.route("/api/register", methods=["POST"])
def register():
    name = request.form.get("name")
    greeting = request.form.get("greeting", f"欢迎 {name}")
    file = request.files.get("image")

    if not name or not file:
        return jsonify({"error": "need name and image"}), 400

    img_array = np.frombuffer(file.read(), np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)

    faces = face_app.get(img)
    if not faces:
        return jsonify({"error": "no face detected"}), 400

    embedding = faces[0].embedding
    faces_dir = os.path.join(DATA_DIR, "known_faces")
    os.makedirs(faces_dir, exist_ok=True)

    emb_path = os.path.join(faces_dir, f"{name}.npy")
    np.save(emb_path, embedding)

    meta_path = os.path.join(faces_dir, "faces_meta.json")
    meta = {}
    if os.path.exists(meta_path):
        with open(meta_path, "r") as f:
            meta = json.load(f)

    meta[name] = {
        "embedding_file": emb_path,
        "greeting": greeting,
        "registered_at": datetime.now().isoformat(),
    }
    with open(meta_path, "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    known_faces[name] = {"embedding": embedding, "greeting": greeting}

    return jsonify({"status": "ok", "name": name})


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "known_faces": len(known_faces)})


load_known_faces()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
```

**Step 4: 编写配置文件**

```python
# face-recognition/config.py
import os

DATA_DIR = os.environ.get("DATA_DIR", "/data")
MODEL_DIR = os.environ.get("MODEL_DIR", "/models")
SIMILARITY_THRESHOLD = float(os.environ.get("SIMILARITY_THRESHOLD", "0.45"))
```

**Step 5: 将人脸服务加入 docker-compose.yml**

在 `docker-compose.yml` 的 services 下追加：

```yaml
  face-recognition:
    container_name: face-recognition
    build: ./face-recognition
    ports:
      - "5000:5000"
    restart: unless-stopped
    volumes:
      - ./face-data:/data
      - ./face-models:/models
    environment:
      - DATA_DIR=/data
      - MODEL_DIR=/models
      - SIMILARITY_THRESHOLD=0.45
    deploy:
      resources:
        limits:
          memory: 2G
```

**Step 6: Commit**

```bash
git add face-recognition/ docker-compose.yml
git commit -m "feat: add InsightFace face recognition service"
```

---

## 阶段二：Tuya 智能面板安装（Day 2-3）

### Task 4: Tuya 灯光智能开关安装与接入

**前置条件:** 确认原有灯开关底盒接线（拆开面板拍照确认）

**Step 1: 购买 Tuya WiFi 智能开关**

选购要点：
- 1路 WiFi 开关（86型面板）
- 支持 Tuya / Smart Life App
- 需要零线版（N）或免零线版（根据底盒是否有零线选择）
- 推荐：涂鸦方案 1路 WiFi 开关（淘宝 ¥25-40）

**Step 2: 安装替换**

```
⚠️ 断电操作！

1. 关闭对应空气开关
2. 拆除原有面板（2颗螺丝）
3. 拍照记录原接线
4. 按新面板端子标注接线：
   - L  (火线输入) ← 原火线
   - L1 (灯线输出) ← 原灯线
   - N  (零线)     ← 原零线（如有）
5. 装回面板，恢复供电
```

**Step 3: Tuya 配网 + 获取 LocalTuya 所需信息**

```bash
# 1. 下载 Tuya Smart / Smart Life App
# 2. 添加设备 → 配网 → 确认开关可正常控制

# 3. 获取 LocalTuya 接入所需信息
# 方法：使用 tuya-cli 或 tinytuya 获取 local_key
pip install tinytuya
python -c "
import tinytuya
# 输入 Tuya App 中设备的虚拟 ID 和账号信息
# 扫描局域网设备
devices = tinytuya.deviceScan()
for d in devices:
    print(d)
"
# 记录每个设备的：device_id、local_key、ip_address
```

**Step 4: 在 HA 中配置 LocalTuya 集成**

```
HA 界面操作：
1. Settings > Devices & Services > Add Integration
2. 搜索 "LocalTuya" 并安装（HACS 安装，需先添加 HACS）
3. 配置设备：
   - Host: Tuya 开关的 IP 地址
   - Device ID: 从上一步获取
   - Local Key: 从上一步获取
   - Protocol Version: 3.3
4. 选择实体类型：Switch
5. 映射 DPS: 找到控制开关的 DP（通常是 dp 1）
6. 完成后实体：switch.tuya_light_switch
```

**Step 5: 验证**

```
在 HA 中点击开关实体 → 灯应亮灭正常
同时按物理面板按钮 → HA 状态应同步更新
```

**Step 6: Commit**

```bash
git add docs/hardware/tuya-light-setup.md
git commit -m "docs: add Tuya light switch setup guide"
```

---

### Task 5: Tuya 空调智能温控面板安装与接入（待确认接线后执行）

**前置条件:** 拆开原空调墙控面板，拍照确认品牌、接线端子数量和标注。根据结果选择对应型号的 Tuya 温控面板。

**Step 1: 确认空调面板类型**

拆开原面板后，根据以下情况判断：

| 接线情况 | 面板类型 | 推荐购买 |
|----------|----------|----------|
| 2根线 (L + N 或总线) | RS485 总线型 | 需确认协议，可能需要专用网关 |
| 3-4根线 (L, N, 通讯A/B) | 有线通讯型 | Tuya 中央空调温控面板 |
| 4-6根线 (L, N, 高/中/低风速等) | 多线控制型 | Tuya 风机盘管温控器 |

**Step 2: 购买对应 Tuya 温控面板**

推荐型号（需根据接线确认）：
- **风机盘管型**：Tuya WiFi 风机盘管温控器（¥50-100）— 支持 L/N/高/中/低速阀控
- **中央空调型**：Tuya WiFi VRF 温控面板（¥80-150）— 支持主流品牌通讯协议

选购要点：
- 86型面板尺寸（替换原有面板）
- 支持 Tuya / Smart Life App
- WiFi 版本（非 Zigbee 版，方便 LocalTuya 接入）

**Step 3: 安装替换**

```
⚠️ 断电操作！

1. 关闭空调电源
2. 拆除原温控面板
3. 拍照记录接线
4. 按新面板端子标注一一对应接线
5. 装回面板，恢复供电
6. 验证面板可正常控制空调
```

**Step 4: Tuya 配网 + LocalTuya 接入**

同 Task 4 的 Step 3-4，额外配置 Climate 实体类型：
- DPS 映射：开关(dp 1)、模式(dp 2)、温度设定(dp 3)、当前温度(dp 4)、风速(dp 5)
- 完成后实体：climate.tuya_ac_thermostat

**Step 5: Commit**

```bash
git add docs/hardware/tuya-ac-setup.md
git commit -m "docs: add Tuya AC thermostat setup guide"
```

---

## 阶段三：ESP32 语音终端 + 摄像头（Day 3-4）

### Task 6: ESP32-S3 语音终端

**Files:**
- Create: `esphome/voice-satellite.yaml`
- Create: `esphome/secrets.yaml`
- Create: `docs/wiring/voice-satellite-wiring.md`

**Step 1: ESPHome 声控节点配置**

```yaml
# esphome/voice-satellite.yaml
substitutions:
  name: "smartlab-voice"
  friendly_name: "SmartLab 语音终端"

esphome:
  name: ${name}
  friendly_name: ${friendly_name}

esp32:
  board: esp32-s3-devkitc-1
  framework:
    type: arduino

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password
  ap:
    ssid: "${name} Fallback"

logger:
api:
  encryption:
    key: !secret api_encryption_key

ota:
  - platform: esphome

# I2S 麦克风配置 (INMP441)
i2s_audio:
  - i2s_lrclk_pin: GPIO4
    i2s_bclk_pin: GPIO5

microphone:
  - platform: i2s_audio
    id: lab_mic
    i2s_din_pin: GPIO6
    adc_type: external
    pdm: false

# 唤醒词检测 + 语音助手
voice_assistant:
  microphone: lab_mic
  speaker: lab_speaker
  use_wake_word: true
  noise_suppression_level: 2
  auto_gain: 31dBFS
  volume_multiplier: 2.0
  on_listening:
    - light.turn_on:
        id: status_led
        effect: "pulse"
  on_stt_end:
    - light.turn_off:
        id: status_led
  on_tts_end:
    - light.turn_on:
        id: status_led
  on_end:
    - light.turn_off:
        id: status_led

# I2S 功放输出 (MAX98357A)
speaker:
  - platform: i2s_audio
    id: lab_speaker
    i2s_dout_pin: GPIO7
    dac_type: external

# 状态指示灯
light:
  - platform: ws2812x
    id: status_led
    name: "Status LED"
    pin: GPIO8
    num_leds: 1
    effects:
      - pulse:
          name: "pulse"
          transition_length: 0.5s
```

**Step 2: 创建 secrets 文件**

```yaml
# esphome/secrets.yaml
wifi_ssid: "YourWiFiSSID"
wifi_password: "YourWiFiPassword"
api_encryption_key: "用 python3 -c 'import secrets; print(secrets.token_hex(32))' 生成"
```

**Step 3: 接线文档**

```
ESP32-S3 + INMP441 麦克风 + MAX98357A 功放接线：

INMP441 麦克风:
  VDD  → 3.3V
  GND  → GND
  SCK  → GPIO5  (I2S BCLK)
  WS   → GPIO4  (I2S LRCLK)
  SD   → GPIO6  (I2S DIN)

MAX98357A 功放:
  VDD  → 5V
  GND  → GND
  BCLK → GPIO5  (I2S BCLK, 与麦克风共享)
  LRC  → GPIO4  (I2S LRCLK, 与麦克风共享)
  DIN  → GPIO7  (I2S DOUT)

WS2812B 状态灯:
  VCC  → 5V
  GND  → GND
  DIN  → GPIO8
```

**Step 4: 刷写固件**

```bash
# 方法一：通过 HA ESPHome 插件刷写（推荐）
# 在 HA 中安装 ESPHome add-on → 添加设备 → 选择 smartlab-voice → OTA 刷写

# 方法二：USB 刷写首次固件
# 按住 ESP32-S3 Boot 键 → 连接 USB → 刷写
pip install esphome
esphome run esphome/voice-satellite.yaml
```

**Step 5: Commit**

```bash
echo "esphome/secrets.yaml" >> .gitignore
git add esphome/voice-satellite.yaml esphome/secrets.yaml docs/wiring/ .gitignore
git commit -m "feat: add ESP32-S3 voice satellite config"
```

---

### Task 7: 摄像头人脸识别集成

**Files:**
- Create: `face-recognition/camera_poll.py`
- Create: `homeassistant/packages/face_recognition.yaml`

**Step 1: 编写摄像头轮询脚本**

```python
# face-recognition/camera_poll.py
import os
import time
import logging
import requests
import cv2

logger = logging.getLogger("CameraPoll")

CAMERA_URL = os.environ.get("CAMERA_URL", "rtsp://192.168.1.200:554/stream1")
POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL", "3"))
FACE_API = os.environ.get("FACE_API", "http://localhost:5000")
HA_WEBHOOK = os.environ.get("HA_WEBHOOK", "http://localhost:8123/api/webhook/face_detected")
HA_TOKEN = os.environ.get("HA_TOKEN", "")


def poll_camera():
    cap = cv2.VideoCapture(CAMERA_URL)
    if not cap.isOpened():
        logger.error(f"Cannot open camera: {CAMERA_URL}")
        return

    last_cooldown = {}

    while True:
        ret, frame = cap.read()
        if not ret:
            logger.warning("Failed to read frame, reconnecting...")
            cap.release()
            time.sleep(5)
            cap = cv2.VideoCapture(CAMERA_URL)
            continue

        _, img_encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])

        try:
            resp = requests.post(
                f"{FACE_API}/api/recognize",
                files={"image": ("frame.jpg", img_encoded.tobytes())},
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                for person in data.get("recognized", []):
                    name = person["name"]
                    now = time.time()

                    if name in last_cooldown and now - last_cooldown[name] < 30:
                        continue
                    last_cooldown[name] = now

                    headers = {
                        "Authorization": f"Bearer {HA_TOKEN}",
                        "Content-Type": "application/json",
                    }
                    payload = {
                        "name": name,
                        "is_known": person["is_known"],
                        "confidence": person["confidence"],
                        "greeting": person.get("greeting", ""),
                    }
                    requests.post(HA_WEBHOOK, json=payload, headers=headers, timeout=5)
                    logger.info(f"Detected: {name} ({person['confidence']:.2f})")

        except requests.RequestException as e:
            logger.error(f"API request failed: {e}")

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    poll_camera()
```

**Step 2: HA 人脸识别自动化配置**

```yaml
# homeassistant/packages/face_recognition.yaml

automation:
  - id: face_known_member_greeting
    alias: "识别到成员 - 播报欢迎语"
    trigger:
      - platform: webhook
        webhook_id: face_detected
        allowed_methods:
          - POST
    condition:
      - condition: template
        value_template: "{{ trigger.json.is_known == true }}"
    action:
      - service: tts.speak
        target:
          entity_id: tts.piper
        data:
          message: "{{ trigger.json.greeting }}"

  - id: face_unknown_alert
    alias: "识别到陌生人 - 语音报警"
    trigger:
      - platform: webhook
        webhook_id: face_detected
        allowed_methods:
          - POST
    condition:
      - condition: template
        value_template: "{{ trigger.json.is_known == false }}"
    action:
      - service: tts.speak
        target:
          entity_id: tts.piper
        data:
          message: "注意，检测到陌生人进入实验室"
      - service: persistent_notification.create
        data:
          title: "陌生人警报"
          message: "检测到陌生人进入，请查看监控"
```

**Step 3: 将 camera_poll 加入 docker-compose.yml**

```yaml
  camera-poll:
    container_name: camera-poll
    build: ./face-recognition
    restart: unless-stopped
    volumes:
      - ./face-data:/data
    environment:
      - CAMERA_URL=rtsp://192.168.1.200:554/stream1
      - FACE_API=http://face-recognition:5000
      - HA_WEBHOOK=http://homeassistant:8123/api/webhook/face_detected
      - HA_TOKEN=${HA_TOKEN}
      - POLL_INTERVAL=3
    depends_on:
      - face-recognition
      - homeassistant
    command: python camera_poll.py
```

**Step 4: Commit**

```bash
git add face-recognition/camera_poll.py homeassistant/packages/ docker-compose.yml
git commit -m "feat: add camera polling and HA face recognition automations"
```

---

## 阶段四：声控自动化集成（Day 4-5）

### Task 8: 声控自动化配置

**Files:**
- Create: `homeassistant/automations.yaml`
- Create: `homeassistant/scripts.yaml`

**Step 1: 编写声控自动化规则**

```yaml
# homeassistant/automations.yaml

# 声控开灯
- id: voice_light_on
  alias: "声控 - 开灯"
  trigger:
    - platform: conversation
      command:
        - "打开灯"
        - "开灯"
        - "把灯打开"
  action:
    - service: switch.turn_on
      target:
        entity_id: switch.tuya_light_switch
    - service: tts.speak
      target:
        entity_id: tts.piper
      data:
        message: "好的，灯已打开"

# 声控关灯
- id: voice_light_off
  alias: "声控 - 关灯"
  trigger:
    - platform: conversation
      command:
        - "关闭灯"
        - "关灯"
        - "把灯关掉"
  action:
    - service: switch.turn_off
      target:
        entity_id: switch.tuya_light_switch
    - service: tts.speak
      target:
        entity_id: tts.piper
      data:
        message: "好的，灯已关闭"

# 声控开空调
- id: voice_ac_on
  alias: "声控 - 开空调"
  trigger:
    - platform: conversation
      command:
        - "打开空调"
        - "开空调"
  action:
    - service: climate.turn_on
      target:
        entity_id: climate.tuya_ac_thermostat
    - service: tts.speak
      data:
        message: "好的，空调已开启"

# 声控调温度
- id: voice_ac_temp
  alias: "声控 - 调温度"
  trigger:
    - platform: conversation
      command:
        - "把空调调到{temperature}度"
        - "空调{temperature}度"
  action:
    - service: climate.set_temperature
      target:
        entity_id: climate.tuya_ac_thermostat
      data:
        temperature: "{{ trigger.slots.temperature | int }}"
    - service: tts.speak
      data:
        message: "好的，空调已设为{{ trigger.slots.temperature }}度"

# 声控关空调
- id: voice_ac_off
  alias: "声控 - 关空调"
  trigger:
    - platform: conversation
      command:
        - "关闭空调"
        - "关空调"
  action:
    - service: climate.turn_off
      target:
        entity_id: climate.tuya_ac_thermostat
    - service: tts.speak
      data:
        message: "好的，空调已关闭"
```

**Step 2: Commit**

```bash
git add homeassistant/automations.yaml
git commit -m "feat: add voice control automations for Tuya light and AC"
```

---

## 阶段五：测试与工具（Day 5-6）

### Task 9: 人脸注册与管理工具

**Files:**
- Create: `tools/register_face.py`
- Create: `tools/annotate_unknown.py`

**Step 1: 人脸注册脚本**

```python
# tools/register_face.py
import requests
import sys
import cv2

FACE_API = "http://192.168.1.100:5000"


def register_from_camera(name, greeting=None):
    cap = cv2.VideoCapture(0)
    print(f"请将 {name} 的脸对准摄像头，按空格拍照，按 q 退出")

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        cv2.imshow("Register Face", frame)
        key = cv2.waitKey(1)

        if key == ord(" "):
            _, img_encoded = cv2.imencode(".jpg", frame)
            data = {"name": name}
            if greeting:
                data["greeting"] = greeting
            resp = requests.post(
                f"{FACE_API}/api/register",
                data=data,
                files={"image": ("face.jpg", img_encoded.tobytes())},
            )
            print(f"注册结果: {resp.json()}")
            break
        elif key == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()


def register_from_file(name, image_path, greeting=None):
    with open(image_path, "rb") as f:
        data = {"name": name}
        if greeting:
            data["greeting"] = greeting
        resp = requests.post(
            f"{FACE_API}/api/register",
            data=data,
            files={"image": (image_path, f)},
        )
        print(f"注册结果: {resp.json()}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法:")
        print("  python register_face.py <姓名> --camera [欢迎语]")
        print("  python register_face.py <姓名> <图片路径> [欢迎语]")
        sys.exit(1)

    name = sys.argv[1]
    if sys.argv[2] == "--camera":
        greeting = sys.argv[3] if len(sys.argv) > 3 else None
        register_from_camera(name, greeting)
    else:
        image_path = sys.argv[2]
        greeting = sys.argv[3] if len(sys.argv) > 3 else None
        register_from_file(name, image_path, greeting)
```

**Step 2: 陌生人标注脚本**

```python
# tools/annotate_unknown.py
import os
import cv2
import requests

UNKNOWN_DIR = "./face-data/unknown_visitors"
FACE_API = "http://192.168.1.100:5000"


def annotate():
    files = sorted([f for f in os.listdir(UNKNOWN_DIR) if f.endswith(".jpg")])
    if not files:
        print("没有待标注的陌生人照片")
        return

    for i, filename in enumerate(files):
        filepath = os.path.join(UNKNOWN_DIR, filename)
        img = cv2.imread(filepath)
        cv2.imshow(f"Unknown [{i+1}/{len(files)}]", img)

        print(f"\n照片 {i+1}/{len(files)}: {filename}")
        name = input("输入姓名注册 (回车跳过, del 删除): ").strip()

        if name and name != "del":
            greeting = input(f"欢迎语 (默认: 欢迎 {name}): ").strip()
            greeting = greeting or f"欢迎 {name}"

            with open(filepath, "rb") as f:
                resp = requests.post(
                    f"{FACE_API}/api/register",
                    data={"name": name, "greeting": greeting},
                    files={"image": (filename, f)},
                )
            print(f"注册结果: {resp.json()}")
            os.remove(filepath)
        elif name == "del":
            os.remove(filepath)
            print("已删除")
        else:
            print("跳过")

        cv2.destroyAllWindows()


if __name__ == "__main__":
    annotate()
```

**Step 3: Commit**

```bash
git add tools/
git commit -m "feat: add face registration and annotation tools"
```

---

## 硬件采购清单

### 必购清单

| 序号 | 设备 | 型号/规格 | 数量 | 单价(参考) | 小计 | 备注 |
|------|------|-----------|------|-----------|------|------|
| 1 | **中枢存储** | 64GB MicroSD 卡 (Class 10 / A2) | 1 | ¥50 | ¥50 | 如有 eMMC 可省略 |
| 2 | **灯光开关** | Tuya WiFi 1路智能开关 86型 | 1 | ¥35 | ¥35 | 确认底盒有无零线再选型号 |
| 3 | **空调面板** | Tuya WiFi 中央空调温控器 86型 | 1 | ¥80 | ¥80 | 拆原面板确认接线后再买具体型号 |
| 4 | **语音终端** | ESP32-S3-DEVKITC-1 开发板 | 1 | ¥40 | ¥40 | |
| 5 | **麦克风** | INMP441 I2S MEMS 麦克风模块 | 1 | ¥10 | ¥10 | |
| 6 | **功放** | MAX98357A I2S 功放模块 | 1 | ¥8 | ¥8 | |
| 7 | **喇叭** | 3W 4Ω 全频喇叭 (40mm) | 1 | ¥8 | ¥8 | |
| 8 | **状态灯** | WS2812B RGB LED | 1 | ¥2 | ¥2 | 可选 |
| 9 | **摄像头** | WiFi 网络摄像头 (RTSP 支持) | 1 | ¥180 | ¥180 | 推荐海康/大华/TP-Link |
| 10 | **杜邦线** | 母对母 + 公对母各一包 | 2 | ¥5 | ¥10 | |
| 11 | **USB 电源** | 5V 2A USB 适配器 + Type-C 线 | 1 | ¥15 | ¥15 | 供 ESP32-S3 |
| | | | | **合计** | **~¥440** | 不含已有 Orange Pi 5 |

### 可选/备用

| 序号 | 设备 | 用途 | 单价 |
|------|------|------|------|
| 1 | USB 摄像头 (用于人脸注册工具) | 在电脑端运行 register_face.py 注册人脸 | ¥30-60 |
| 2 | ESP32-S3 外壳 (3D 打印) | 语音终端保护 | ¥15 |
| 3 | 网线 (Cat6) | Orange Pi 5 有线连接路由器 | ¥10 |

### 购买注意事项

1. **灯光开关**：拆开原面板确认底盒有无零线 → 有零线买"零线版"（更稳定），无零线买"单火版"
2. **空调面板**：必须先拆原面板拍照确认接线端子数量和标注，再选择对应型号
3. **摄像头**：确认支持 RTSP/ONVIF 协议，很多低价摄像头只有云端 App 不支持 RTSP，购买前咨询客服
4. **ESP32-S3**：注意买 S3 版本（双核 + I2S 支持），不是普通 ESP32

---

## 实施时间线

| 天数 | 任务 | 产出 |
|------|------|------|
| Day 1 | Orange Pi 5 系统 + Docker + HA + 语音服务 | 中枢就绪，HA 可访问 |
| Day 2 | 人脸识别服务部署 + Tuya 灯光开关安装替换 | 人脸 API 可用，灯接入 HA |
| Day 3 | Tuya 空调面板安装（如已确认型号） + ESP32 语音终端 | 空调接入 HA，语音可用 |
| Day 4 | 摄像头部署 + 人脸识别联调 | 识别+播报链路打通 |
| Day 5 | 声控自动化配置 + 全功能联调 | 声控灯/空调可用 |
| Day 6 | 人脸注册 + 陌生人标注 + 整体调优 | 交付 |

---

## 后续扩展方向（本次不做，预留）

- 门禁联动：人脸识别 + 电磁锁，成员自动开门
- 环境监测：CO2/PM2.5 传感器，超标自动开新风
- 手机推送：接入飞书/企业微信 webhook
- 多房间扩展：每个房间加装 Tuya 开关
- 数据看板：Grafana 展示考勤、能耗、环境数据
