#!/bin/bash
# Wyoming Satellite 启动脚本
# RK1126B 语音终端：C930e USB 麦克风拾音 + 蓝牙音响输出
# 通过 Wyoming 协议与 Home Assistant 对接

set -euo pipefail

VOICE_ENV="${VOICE_ENV:-/etc/smartlab/voice.env}"
if [ -f "${VOICE_ENV}" ]; then
    # shellcheck source=/dev/null
    . "${VOICE_ENV}"
fi

VOICE_MODE="${VOICE_MODE:-mqtt_alert}"
HA_HOST="${HA_HOST:-192.168.1.100}"
MQTT_HOST="${MQTT_HOST:-192.168.50.55}"
MQTT_PORT="${MQTT_PORT:-1883}"
MQTT_TOPIC="${MQTT_TOPIC:-smartlab/alerts/tts}"
TTS_ENGINE="${TTS_ENGINE:-piper}"
PIPER_BIN="${PIPER_BIN:-/opt/piper/runtime/piper}"
PIPER_MODEL="${PIPER_MODEL:-/opt/piper/voices/zh_CN-huayan-medium.onnx}"
PIPER_ESPEAK_DATA="${PIPER_ESPEAK_DATA:-/opt/piper/runtime/espeak-ng-data}"
PIPER_LEAD_SILENCE_SECONDS="${PIPER_LEAD_SILENCE_SECONDS:-0.2}"
TTS_CACHE_DIR="${TTS_CACHE_DIR:-/tmp/smartlab-tts-cache}"
ALERT_COOLDOWN_SECONDS="${ALERT_COOLDOWN_SECONDS:-0}"
MIC_DEVICE="${MIC_DEVICE:-default}"
SPEAKER_DEVICE="${SPEAKER_DEVICE:-default}"
SATELLITE_NAME="${SATELLITE_NAME:-smartlab-rk1126b}"
WAKE_WORD_NAME="${WAKE_WORD_NAME:-hey_jarvis}"
PYTHON_BIN="${PYTHON_BIN:-/opt/smartlab/bin/python}"
PIP_BIN="${PIP_BIN:-/opt/smartlab/bin/pip}"
WYOMING_DIR="${WYOMING_DIR:-/opt/wyoming-satellite}"

if [ ! -x "${PYTHON_BIN}" ]; then
    PYTHON_BIN="$(command -v python3)"
fi

if [ ! -x "${PIP_BIN}" ]; then
    PIP_BIN="$(command -v pip3 || command -v pip)"
fi

if [ "${VOICE_MODE}" = "mqtt_alert" ]; then
    BRIDGE="${SMARTLAB_MQTT_AUDIO_BRIDGE:-/opt/smartlab-voice/smartlab_mqtt_audio_bridge.py}"
    echo "Starting SmartLab MQTT audio bridge..."
    echo "  MQTT: ${MQTT_HOST}:${MQTT_PORT}"
    echo "  Topic: ${MQTT_TOPIC}"
    echo "  TTS: ${TTS_ENGINE}"
    exec "${PYTHON_BIN}" "${BRIDGE}" \
        --host "${MQTT_HOST}" \
        --port "${MQTT_PORT}" \
        --topic "${MQTT_TOPIC}" \
        --tts-engine "${TTS_ENGINE}" \
        --piper-bin "${PIPER_BIN}" \
        --piper-model "${PIPER_MODEL}" \
        --piper-espeak-data "${PIPER_ESPEAK_DATA}" \
        --piper-lead-silence-seconds "${PIPER_LEAD_SILENCE_SECONDS}" \
        --tts-cache-dir "${TTS_CACHE_DIR}" \
        --cooldown-seconds "${ALERT_COOLDOWN_SECONDS}"
fi

echo "Starting Wyoming Satellite..."
echo "  HA: ${HA_HOST}"
echo "  MIC: ${MIC_DEVICE}"
echo "  Speaker: ${SPEAKER_DEVICE}"
echo "  Wake word: ${WAKE_WORD_NAME}"
echo "  Python: ${PYTHON_BIN}"

# 安装 Wyoming Satellite（首次运行）
if [ ! -d "${WYOMING_DIR}" ]; then
    echo "Installing wyoming-satellite..."
    git clone https://github.com/rhasspy/wyoming-satellite.git "${WYOMING_DIR}"
    "${PIP_BIN}" install -r "${WYOMING_DIR}/requirements.txt"
fi

# 查看 USB 音频设备
echo "Available audio devices:"
arecord -l 2>/dev/null || true

cd "${WYOMING_DIR}"

"${PYTHON_BIN}" __main__.py \
    --name "${SATELLITE_NAME}" \
    --uri "tcp://0.0.0.0:10700" \
    --mic-command "arecord -D ${MIC_DEVICE} -r 16000 -c 1 -f S16_LE -t raw" \
    --snd-command "aplay -D ${SPEAKER_DEVICE} -r 22050 -c 1 -f S16_LE -t raw" \
    --wake-word-name "${WAKE_WORD_NAME}" \
    --wake-uri "tcp://${HA_HOST}:10400" \
    --stt-uri "tcp://${HA_HOST}:10300" \
    --tts-uri "tcp://${HA_HOST}:10200" \
    --debug
