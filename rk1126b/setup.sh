#!/bin/bash
# RK1126B 环境初始化脚本
# 在 RK1126B 板子上执行（需先刷入嵌入式 Linux）

set -e

echo "=== 1. 安装系统依赖 ==="
sudo apt update && sudo apt install -y \
    python3 python3-pip python3-venv \
    bluetooth bluez bluez-tools \
    pulseaudio pulseaudio-module-bluetooth \
    v4l-utils \
    git wget curl \
    libopencv-dev \
    libasound2-dev

echo "=== 2. 创建 Python 虚拟环境 ==="
python3 -m venv /opt/smartlab
source /opt/smartlab/bin/activate

echo "=== 3. 安装 Python 依赖 ==="
pip install --upgrade pip
pip install -r /opt/smartlab-face/requirements.txt
pip install -r /opt/smartlab-voice/requirements.txt

echo "=== 4. 配置蓝牙音频 ==="
# 将蓝牙音响配对（需手动操作）
echo "请执行 bluetoothctl 配对蓝牙音响："
echo "  bluetoothctl"
echo "  power on"
echo "  scan on"
echo "  pair <MAC地址>"
echo "  connect <MAC地址>"
echo "  trust <MAC地址>"

echo "=== 5. 配置 PulseAudio 蓝牙输出 ==="
sudo sed -i 's/load-module module-console-kit/# load-module module-console-kit/' /etc/pulse/default.pa 2>/dev/null || true
cat << 'EOF' | sudo tee -a /etc/pulse/default.pa
# SmartLab Bluetooth Audio
load-module module-bluez5-discover
load-module module-native-protocol-tcp auth-anonymous=1
EOF

echo "=== 6. 验证摄像头 ==="
v4l2-ctl --list-devices
echo "摄像头设备应显示为 /dev/video0 或类似"

echo "=== 完成 ==="
echo "下一步: 复制 face-recognition 和 wyoming-satellite 配置到 /opt/smartlab-*"
echo "然后启动服务: sudo systemctl start smartlab-face smartlab-voice"
