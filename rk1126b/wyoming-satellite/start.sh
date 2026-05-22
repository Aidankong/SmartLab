#!/bin/bash
# Wyoming Satellite 启动脚本
# RK1126B 语音终端：C930e USB 麦克风拾音 + 蓝牙音响输出
# 通过 Wyoming 协议与 Home Assistant 对接

set -e

HA_HOST="${HA_HOST:-192.168.1.100}"
HA_PORT="${HA_PORT:-10300}"
MIC_DEVICE="${MIC_DEVICE:-default}"
SPEAKER_DEVICE="${SPEAKER_DEVICE:-default}"
SATELLITE_NAME="${SATELLITE_NAME:-smartlab-rk1126b}"

echo "Starting Wyoming Satellite..."
echo "  HA: ${HA_HOST}:${HA_PORT}"
echo "  MIC: ${MIC_DEVICE}"
echo "  Speaker: ${SPEAKER_DEVICE}"

# 安装 Wyoming Satellite（首次运行）
if [ ! -d "/opt/wyoming-satellite" ]; then
    echo "Installing wyoming-satellite..."
    cd /opt
    git clone https://github.com/rhasspy/wyoming-satellite.git
    cd wyoming-satellite
    pip install -r requirements.txt
fi

# 查看 USB 音频设备
echo "Available audio devices:"
arecord -l 2>/dev/null || true

cd /opt/wyoming-satellite

python3 __main__.py \
    --name "${SATELLITE_NAME}" \
    --uri "tcp://0.0.0.0:10700" \
    --mic-command "arecord -D ${MIC_DEVICE} -r 16000 -c 1 -f S16_LE -t raw" \
    --snd-command "aplay -D ${SPEAKER_DEVICE} -r 22050 -c 1 -f S16_LE -t raw" \
    --wake-word-name "hey_jarvis" \
    --wake-uri "tcp://${HA_HOST}:10400" \
    --stt-uri "tcp://${HA_HOST}:10300" \
    --tts-uri "tcp://${HA_HOST}:10200" \
    --debug
