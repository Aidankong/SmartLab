# SmartLab LLM Agent

First-pass local command agent for SmartLab. It turns a text command into a
small whitelisted tool call, executes safe Home Assistant actions, and publishes
the spoken response to the existing MQTT TTS topic.

The assistant persona is **Friday**. Keep service names, package names, MQTT
topics, and host paths under `SmartLab`; use Friday for spoken identity and
conversational prompts. The temporary local wake word is the official
OpenWakeWord `hey_jarvis` model until a custom Friday model is trained.

## Current Scope

- Model host: Ollama running Qwen2.5-14B on `192.168.50.66`
- Safe tools:
  - `light_control` for `switch.lab_light`
  - `query_state` for `switch.lab_light`
  - `weather_query` for the lab's configured location
  - `chat` for short replies
- Explicitly blocked:
  - door control
  - arm/base movement
  - power or other high-risk actions

## Environment

Set these on the machine running the agent:

```powershell
$env:SMARTLAB_OLLAMA_URL="http://192.168.50.66:11434"
$env:SMARTLAB_OLLAMA_MODEL="qwen2.5:14b"
$env:SMARTLAB_HA_URL="http://192.168.50.55:8123"
$env:SMARTLAB_HA_TOKEN="<Home Assistant long-lived access token>"
$env:SMARTLAB_MQTT_HOST="192.168.50.55"
$env:SMARTLAB_TTS_TOPIC="smartlab/alerts/tts"
$env:SMARTLAB_REQUEST_TIMEOUT="30"
$env:SMARTLAB_LOCATION_NAME="苏州昆山"
$env:SMARTLAB_LATITUDE="31.37762"
$env:SMARTLAB_LONGITUDE="120.95431"
$env:SMARTLAB_TIMEZONE="Asia/Shanghai"
$env:SMARTLAB_WEATHER_PROVIDER="openmeteo"
```

Optional extra light aliases:

```powershell
$env:SMARTLAB_LIGHT_ENTITIES="lab=switch.lab_light,实验室=switch.lab_light,default=switch.lab_light"
```

## Run

Text command:

```powershell
python -m services.llm_agent "Friday，介绍一下实验室"
```

Interactive mode:

```powershell
python -m services.llm_agent
```

No speech output while testing:

```powershell
python -m services.llm_agent --no-tts "查询实验室灯状态"
```

HTTP API for RK1126B and other local clients:

```powershell
python -m services.llm_agent --serve --host 0.0.0.0 --port 8765
```

Systemd deployment on the Qwen/Ollama host:

```powershell
$env:SMARTLAB_REMOTE_PASSWORD="<temporary lab password>"
python tools/deploy_llm_agent.py
Remove-Item Env:\SMARTLAB_REMOTE_PASSWORD
```

The installed service is:

```text
smartlab-llm-agent.service
```

It starts `/api/audio` with lazy ASR initialization, so `/api/text` and
`/api/welcome` become available immediately. The first audio request loads the
local faster-whisper model. If the model is missing, `/api/audio` returns 503
quickly instead of trying to download from the internet.

Text API:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8765/api/text `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"text":"Friday，介绍一下实验室","speak":true}'
```

Transcribe-only API for ASR polling wake detection:

```text
POST /api/transcribe
{
  "format": "wav",
  "audio_base64": "<base64 wav bytes>"
}
```

Say API for fixed local announcements such as wake acknowledgements:

```text
POST /api/say
{
  "text": "你好主人",
  "kind": "wake_ack",
  "speak": true
}
```

Audio API:

```text
POST /api/audio
{
  "format": "wav",
  "audio_base64": "<base64 wav bytes>",
  "speak": true
}
```

`/api/audio` is enabled only when `faster-whisper` is installed on the machine
running the agent. Without ASR it returns `503 ASR is not configured`, while
`/api/text` still works.

Weather questions such as `今天天气怎么样`, `今天会下雨吗`, `外面冷不冷`,
and `要不要带伞` route to the read-only `weather_query` tool. The default lab
location is Suzhou Kunshan (`31.37762, 120.95431`, `Asia/Shanghai`). The
Open-Meteo provider uses the Qwen host's internet connection and does not need
an API key. If the lab moves, update `SMARTLAB_LOCATION_NAME`,
`SMARTLAB_LATITUDE`, `SMARTLAB_LONGITUDE`, and `SMARTLAB_TIMEZONE`.

Recommended ASR settings for the first pass:

```powershell
$env:SMARTLAB_ASR_MODEL="/opt/smartlab-models/faster-whisper-base"
$env:SMARTLAB_ASR_DEVICE="cpu"
$env:SMARTLAB_ASR_COMPUTE_TYPE="int8"
$env:SMARTLAB_ASR_LOCAL_FILES_ONLY="1"
```

If running ASR on a CUDA-capable host:

```powershell
$env:SMARTLAB_ASR_DEVICE="cuda"
$env:SMARTLAB_ASR_COMPUTE_TYPE="float16"
```

## RK1126B Command Capture

The RK1126B side has a small client at:

```text
rk1126b/wyoming-satellite/smartlab_voice_command_client.py
```

It records one WAV command with `arecord`, sends it to the agent `/api/audio`
endpoint, and relies on the agent to publish the spoken reply to
`smartlab/alerts/tts`.

Face welcome API:

```text
POST /api/welcome
{
  "name": "Aidan",
  "is_known": true,
  "speak": true
}
```

This generates a short welcome or visitor notice with the local model. When
`speak` is true, the agent publishes the final text to `smartlab/alerts/tts`.

Example on the RK1126B:

```bash
python3 /opt/smartlab-voice/smartlab_voice_command_client.py \
  --agent-url http://192.168.50.66:8765/api/audio \
  --duration 5 \
  --device hw:0,0 \
  --rate 48000 \
  --channels 2 \
  --ready-beeps 3 \
  --beep-device hw:0,0 \
  --pre-record-delay 0.5
```

This does not replace wake-word detection yet. It is the first one-shot command
capture path for proving:

```text
RK1126B mic -> ASR -> services.llm_agent -> MQTT TTS -> RK1126B speaker
```

For the Wyoming Satellite path, `start.sh` and `smartlab-voice.service` default
`WAKE_WORD_NAME=hey_jarvis`. The spoken assistant identity remains Friday.

Temporary ASR-polling wake loop on RK1126B:

```bash
python3 /opt/smartlab-voice/smartlab_voice_command_client.py \
  --wake-loop \
  --agent-url http://192.168.50.66:8765/api/audio \
  --wake-chunk-seconds 2 \
  --wake-vad-threshold 250 \
  --vad-command \
  --vad-max-seconds 6 \
  --vad-silence-seconds 0.8 \
  --capture-lock-file /tmp/smartlab-voice-capture.lock \
  --device hw:0,0 \
  --rate 48000 \
  --channels 2
```

This loop records short wake chunks, skips low-energy chunks locally before ASR,
calls `/api/transcribe` only for voiced chunks, detects `Hey Jarvis` or
`Jarvis`, says `你好主人` through `/api/say`, then uses local energy VAD to record
until speech ends and sends that command through `/api/audio`. The capture lock
prevents a second command client from opening the same RK1126B microphone and
causing `arecord: Device or resource busy`. This is still ASR-confirmed wake
detection; the local OpenWakeWord mode below is the lower-latency path.

Local OpenWakeWord mode uses the official `hey_jarvis` model:

```bash
python3 /opt/smartlab-voice/smartlab_voice_command_client.py \
  --wake-loop \
  --wake-mode openwakeword \
  --openwakeword-model /opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx \
  --openwakeword-threshold 0.5 \
  --agent-url http://192.168.50.66:8765/api/audio \
  --vad-command \
  --vad-threshold 1800 \
  --device hw:0,0 \
  --rate 48000 \
  --channels 2
```

The RK1126B audio device is stable at 48 kHz stereo, so the client converts
captured wake chunks to 16 kHz mono before feeding OpenWakeWord. The adjacent
`melspectrogram.onnx` and `embedding_model.onnx` files are used automatically
when they live beside `hey_jarvis_v0.1.onnx`.

Prepare the official Jarvis model directory from Windows:

```powershell
python tools\download_friday_wakeword.py `
  --wake-word hey_jarvis `
  --classifier-filename hey_jarvis_v0.1.onnx `
  --classifier-url https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/hey_jarvis_v0.1.onnx `
  --output-dir wakeword-models\hey_jarvis
```

When a custom Friday wake-word classifier exists later, run the same tool with
`--wake-word friday --classifier-filename friday.onnx`.

## Ollama LAN Access Check

From the SmartLab machine:

```powershell
Invoke-RestMethod -Uri http://192.168.50.66:11434/api/tags -TimeoutSec 5
```

If ping works but port `11434` fails, Ollama is probably bound to localhost on
the model laptop. On `192.168.50.66`, start or restart Ollama with LAN binding:

```bash
OLLAMA_HOST=0.0.0.0:11434 ollama serve
```

For a systemd Ollama service:

```bash
sudo systemctl edit ollama
```

Add:

```ini
[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
```

Then:

```bash
sudo systemctl daemon-reload
sudo systemctl restart ollama
sudo ufw allow 11434/tcp
```

## Integration Notes

This service deliberately does not reuse the prototype `voice-assistant-lite`
ZeroMQ device-control path. For SmartLab, ZeroMQ should stay limited to
temporary Orange Pi audio capture experiments. Device control should remain
behind Home Assistant, MQTT/ROS2 bridges, and future safety validators.

The next tool to add should be a read-only sensor query. Mechanical arm tools
should only be added after a separate safety node validates workspace limits,
speed, collision risk, and emergency-stop behavior.
