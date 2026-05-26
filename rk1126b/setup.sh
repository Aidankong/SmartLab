#!/bin/bash
# RK1126B 环境初始化脚本
# 用法：把整个 rk1126b 目录复制到板子上后，在该目录内执行 bash setup.sh。

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FACE_SRC="${SCRIPT_DIR}/face-recognition"
VOICE_SRC="${SCRIPT_DIR}/wyoming-satellite"

VENV_DIR="${SMARTLAB_VENV:-/opt/smartlab}"
FACE_DIR="${SMARTLAB_FACE_DIR:-/opt/smartlab-face}"
VOICE_DIR="${SMARTLAB_VOICE_DIR:-/opt/smartlab-voice}"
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
