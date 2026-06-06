#!/bin/bash
# RK1126B 环境初始化脚本
# 用法：把整个 rk1126b 目录复制到板子上后，在该目录内执行 bash setup.sh。

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FACE_SRC="${SCRIPT_DIR}/face-recognition"
VOICE_SRC="${SCRIPT_DIR}/wyoming-satellite"
MAINT_SRC="${SCRIPT_DIR}/maintenance"

VENV_DIR="${SMARTLAB_VENV:-/opt/smartlab}"
FACE_DIR="${SMARTLAB_FACE_DIR:-/opt/smartlab-face}"
VOICE_DIR="${SMARTLAB_VOICE_DIR:-/opt/smartlab-voice}"
SMARTLAB_ETC="${SMARTLAB_ETC:-/etc/smartlab}"
SYSTEMD_DIR="${SYSTEMD_DIR:-/etc/systemd/system}"

if [ "$(id -u)" -ne 0 ]; then
    echo "请在 RK1126B 上使用 root 执行：sudo bash setup.sh 或直接以 root 登录后执行。" >&2
    exit 1
fi

require_dir() {
    if [ ! -d "$1" ]; then
        echo "缺少目录: $1" >&2
        echo "请确认你复制的是完整 rk1126b 目录，而不是单个 setup.sh。" >&2
        exit 1
    fi
}

require_dir "${FACE_SRC}"
require_dir "${VOICE_SRC}"
require_dir "${MAINT_SRC}"

echo "=== 1. 安装系统依赖 ==="
if command -v apt-get >/dev/null 2>&1; then
    apt-get update
    apt-get install -y \
        python3 python3-pip python3-venv \
        bluetooth bluez bluez-tools \
        pulseaudio pulseaudio-module-bluetooth \
        v4l-utils \
        git wget curl \
        libopencv-dev \
        libasound2-dev
else
    echo "未检测到 apt-get，跳过系统依赖安装；请按板载系统手动安装 Python、OpenCV、BlueZ、PulseAudio、v4l-utils。"
fi

echo "=== 2. 安装 SmartLab 文件到 /opt ==="
mkdir -p "${FACE_DIR}" "${VOICE_DIR}" "${FACE_DIR}/data/known_faces" "${FACE_DIR}/data/unknown_visitors" "${FACE_DIR}/models"
cp -a "${FACE_SRC}/." "${FACE_DIR}/"
cp -a "${VOICE_SRC}/." "${VOICE_DIR}/"
chmod +x "${VOICE_DIR}/start.sh"
if [ -f "${VOICE_DIR}/audio-init.sh" ]; then
    chmod +x "${VOICE_DIR}/audio-init.sh"
fi
if [ -f "${VOICE_DIR}/S93smartlab-voice" ]; then
    chmod +x "${VOICE_DIR}/S93smartlab-voice"
fi

echo "=== 2b. 安装串口维护命令 ==="
mkdir -p /usr/local/bin "${SMARTLAB_ETC}"
cp "${MAINT_SRC}/smartlabctl.py" /usr/local/bin/smartlabctl
chmod 755 /usr/local/bin/smartlabctl
ln -sf /usr/local/bin/smartlabctl /usr/bin/smartlabctl
if [ ! -f "${SMARTLAB_ETC}/audio.env" ]; then
    cat > "${SMARTLAB_ETC}/audio.env" <<'EOF'
# SmartLab audio defaults. Values are read by /opt/smartlab-voice/audio-init.sh.
BT_MAC="5A:50:05:95:B5:A5"
SINK_VOLUME="130%"
MIC_VOLUME="110%"
C930E_CAPTURE="54"
EOF
    chmod 600 "${SMARTLAB_ETC}/audio.env"
fi
if [ ! -f "${SMARTLAB_ETC}/face.env" ]; then
    cat > "${SMARTLAB_ETC}/face.env" <<'EOF'
# SmartLab face node defaults. systemd reads this file when available.
CAMERA_DEVICE="/dev/video52"
FACE_PORT="5000"
FACE_POLL="0"
SIMILARITY_THRESHOLD="0.45"
FACE_ROI_ENABLED="1"
FACE_ROI_HISTORY_FRAMES="6"
FACE_ROI_EXPAND_SCALE="2.4"
FACE_ROI_DETECTOR_WIDTH="360"
FACE_ROI_DETECTOR_HEIGHT="480"
# Optional normalized x1,y1,x2,y2 ROI for a doorway or entry zone.
# FACE_ROI_BOX="0.14,0.43,0.67,0.90"
EOF
    chmod 600 "${SMARTLAB_ETC}/face.env"
fi
if [ ! -f "${SMARTLAB_ETC}/voice.env" ]; then
    cat > "${SMARTLAB_ETC}/voice.env" <<'EOF'
# SmartLab voice defaults. start.sh reads this file when available.
VOICE_MODE="mqtt_alert"
MQTT_HOST="192.168.50.55"
MQTT_PORT="1883"
MQTT_TOPIC="smartlab/alerts/tts"
TTS_ENGINE="piper"
PIPER_BIN="/opt/piper/runtime/piper"
PIPER_MODEL="/opt/piper/voices/zh_CN-huayan-medium.onnx"
PIPER_ESPEAK_DATA="/opt/piper/runtime/espeak-ng-data"
PIPER_LEAD_SILENCE_SECONDS="0.2"
TTS_CACHE_DIR="/tmp/smartlab-tts-cache"
ALERT_COOLDOWN_SECONDS="0"
EOF
    chmod 600 "${SMARTLAB_ETC}/voice.env"
fi

echo "=== 3. 创建 Python 虚拟环境 ==="
python3 -m venv "${VENV_DIR}"
# shellcheck source=/dev/null
source "${VENV_DIR}/bin/activate"

echo "=== 4. 安装 Python 依赖 ==="
python -m pip install --upgrade pip
pip install -r "${FACE_DIR}/requirements.txt"

echo "=== 5. 安装 systemd 服务 ==="
if command -v systemctl >/dev/null 2>&1; then
    cp "${FACE_DIR}/smartlab-face.service" "${SYSTEMD_DIR}/smartlab-face.service"
    cp "${VOICE_DIR}/smartlab-voice.service" "${SYSTEMD_DIR}/smartlab-voice.service"
    systemctl daemon-reload
    systemctl enable smartlab-face.service smartlab-voice.service
else
    echo "未检测到 systemctl，跳过服务安装；可手动运行 ${FACE_DIR}/app.py 和 ${VOICE_DIR}/start.sh。"
    if [ -d /etc/init.d ] && [ -f "${VOICE_DIR}/S42smartlab-audio" ]; then
        cp "${VOICE_DIR}/S42smartlab-audio" /etc/init.d/S42smartlab-audio
        chmod 755 /etc/init.d/S42smartlab-audio
    fi
    if [ -d /etc/init.d ] && [ -f "${FACE_DIR}/S92smartlab-face" ]; then
        cp "${FACE_DIR}/S92smartlab-face" /etc/init.d/S92smartlab-face
        chmod 755 /etc/init.d/S92smartlab-face
    fi
    if [ -d /etc/init.d ] && [ -f "${VOICE_DIR}/S93smartlab-voice" ]; then
        cp "${VOICE_DIR}/S93smartlab-voice" /etc/init.d/S93smartlab-voice
        chmod 755 /etc/init.d/S93smartlab-voice
    fi
fi

echo "=== 6. 配置蓝牙音频提示 ==="
echo "请执行 bluetoothctl 配对蓝牙音响："
echo "  bluetoothctl"
echo "  power on"
echo "  agent on"
echo "  default-agent"
echo "  scan on"
echo "  pair <MAC地址>"
echo "  connect <MAC地址>"
echo "  trust <MAC地址>"

echo "=== 7. 配置 PulseAudio 蓝牙输出 ==="
if [ -f /etc/pulse/default.pa ]; then
    sed -i 's/load-module module-console-kit/# load-module module-console-kit/' /etc/pulse/default.pa 2>/dev/null || true
    if ! grep -q "SmartLab Bluetooth Audio" /etc/pulse/default.pa; then
        cat <<'EOF' | tee -a /etc/pulse/default.pa >/dev/null

# SmartLab Bluetooth Audio
load-module module-bluez5-discover
load-module module-native-protocol-tcp auth-anonymous=1
EOF
    fi
else
    echo "未找到 /etc/pulse/default.pa，跳过 PulseAudio 配置。"
fi

echo "=== 8. 验证摄像头 ==="
if command -v v4l2-ctl >/dev/null 2>&1; then
    v4l2-ctl --list-devices || true
    echo "摄像头设备应显示为 /dev/video0 或类似。"
else
    echo "未检测到 v4l2-ctl，暂时无法列出摄像头设备。"
fi

echo "=== 完成 ==="
echo "已安装到："
echo "  ${FACE_DIR}"
echo "  ${VOICE_DIR}"
echo "服务已启用；如需立即启动："
echo "  systemctl start smartlab-face smartlab-voice"
