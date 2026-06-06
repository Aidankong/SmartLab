# LLM Agent Design

## Current Deployment

The first production-oriented SmartLab agent is intentionally small. Its spoken
assistant persona is **Friday**; `SmartLab` remains the project, service, and
topic namespace. The temporary local wake word is **Hey Jarvis** because
OpenWakeWord ships an official model for it.

```text
User text / ASR transcript after the Hey Jarvis wake word
      |
      v
services.llm_agent
      |
      +-- local Ollama API: Qwen2.5-14B on 192.168.50.66
      +-- safe command router: JSON tool intent only
      +-- Home Assistant REST API for whitelisted light control
      +-- face welcome text generation through /api/welcome
      +-- MQTT TTS publish to smartlab/alerts/tts
```

This replaces the older 4090/Qwen-32B assumption. The current hardware target is
RTX 5000 Ada Laptop with 16GB VRAM, so Qwen2.5-14B through Ollama is the active
baseline. Bigger models can be evaluated later, but the control layer should not
depend on them.

## Agent Boundary

The LLM is only allowed to choose from a small logical tool set. It never returns
Home Assistant entity IDs directly, and it never publishes ROS2 commands.
Non-control phrases such as "介绍一下实验室" stay on the `chat` path even if the
model initially guesses a Home Assistant state query.

| Tool | Status | Description |
|------|--------|-------------|
| light_control | enabled | Maps lab/实验室 to `switch.lab_light`, then calls HA |
| query_state | enabled | Reads `switch.lab_light` state through HA |
| weather_query | enabled | Read-only weather lookup for Suzhou Kunshan |
| chat | enabled | Short non-control response |
| open_door | blocked | Requires future explicit approval workflow |
| arm_control | blocked | Requires future safety validator |
| base_control | blocked | Requires future safety validator |

## First Stable Chain

1. User enters text or future ASR transcript: "打开实验室灯".
2. Agent asks Qwen2.5-14B for a JSON route:
   `{"tool":"light_control","arguments":{"room":"实验室","state":"on"}}`
3. Agent validates room and state against a local whitelist.
4. Agent calls `POST /api/services/switch/turn_on` for `switch.lab_light`.
5. Agent publishes the spoken reply to MQTT topic `smartlab/alerts/tts`.
6. Existing RK1126B/Piper audio bridge speaks the response.

## Current Service State

`smartlab-llm-agent.service` is deployed on `192.168.50.66` and listens on:

```text
http://192.168.50.66:8765
```

Active endpoints:

| Endpoint | Status | Purpose |
|----------|--------|---------|
| GET `/api/health` | enabled | Service health and ASR flag |
| POST `/api/text` | enabled | Text command or chat |
| POST `/api/transcribe` | enabled, model-gated | WAV upload for ASR only, used by temporary ASR wake polling |
| POST `/api/say` | enabled | Publish fixed TTS text such as "你好主人" |
| POST `/api/welcome` | enabled | Short dynamic face welcome or visitor notice |
| POST `/api/audio` | enabled, model-gated | WAV command upload; returns 503 if the local ASR model is missing |

The systemd unit enables ASR through a lazy loader, so the HTTP service is not
blocked by Whisper model loading. The Qwen/Ollama host uses a local model path:

```text
/opt/smartlab-models/faster-whisper-base
```

`SMARTLAB_ASR_LOCAL_FILES_ONLY=1` is intentional because `192.168.50.66` does
not have internet access. If the model is missing, `/api/audio` fails quickly
with 503 instead of attempting a Hugging Face download.

## Voice Command Chain

The current voice path is a one-shot command capture, not continuous dialogue:

```text
RK1126B mic
  -> smartlab_voice_command_client.py records a WAV command
  -> POST http://192.168.50.66:8765/api/audio
  -> optional faster-whisper ASR on the agent host
  -> services.llm_agent handles transcript
  -> Home Assistant action, weather lookup, and/or chat response
  -> MQTT smartlab/alerts/tts
  -> RK1126B Piper speaker output
```

Weather requests are handled by a deterministic read-only tool instead of model
guesswork. The default lab location is Suzhou Kunshan, Jiangsu, China:

```text
SMARTLAB_LOCATION_NAME=苏州昆山
SMARTLAB_LATITUDE=31.37762
SMARTLAB_LONGITUDE=120.95431
SMARTLAB_TIMEZONE=Asia/Shanghai
SMARTLAB_WEATHER_PROVIDER=openmeteo
```

Questions like "今天天气怎么样", "今天会下雨吗", "外面冷不冷", and
"要不要带伞" route to `weather_query`, which calls Open-Meteo from the Qwen
host and returns a short Friday-style Chinese summary.

The same HTTP service also accepts `/api/text`, which is the preferred debug
path and the handoff point for any future ASR implementation that produces a
transcript before calling the agent.
For live human testing, the RK one-shot client can play three ready beeps before
recording with `--ready-beeps 3 --pre-record-delay 0.5`.

The Wyoming Satellite startup path defaults `WAKE_WORD_NAME=hey_jarvis`, while
the assistant's spoken identity remains Friday. The RK client can run an
ASR-polling wake loop:

```text
short RK recording -> local energy gate -> /api/transcribe -> detect Hey Jarvis
  -> /api/say "你好主人"
  -> local VAD command recording -> /api/audio
```

This reduces idle ASR load by dropping silent wake chunks locally, and reduces
command latency because the RK side stops recording after speech ends instead of
waiting for a fixed 4-5 second window. Wake detection is still ASR-confirmed
when `--wake-mode asr` is used.

The RK client also supports the local OpenWakeWord wake path:

```text
48 kHz stereo RK capture -> client downmix/downsample to 16 kHz mono
  -> OpenWakeWord hey_jarvis_v0.1.onnx
  -> /api/say wake acknowledgement
  -> local VAD command recording -> /api/audio
```

The OpenWakeWord runtime and shared feature models are installed on RK1126B.
The loop can use `--wake-mode openwakeword` with
`/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx`. A custom `friday.onnx`
can replace it later after training/export.

`/api/audio` is optional. If ASR dependencies or local model files are missing,
it returns a clear 503 error while `/api/text` remains available.

## Face Welcome Chain

The existing face path remains:

```text
RK1126B face node
  -> Home Assistant webhook /api/webhook/face_detected
  -> HA publishes smartlab/alerts/tts
  -> RK1126B Piper speaker output
```

For dynamic Friday-style greetings, a caller can use:

```text
POST http://192.168.50.66:8765/api/welcome
```

with `name`, `is_known`, and `speak`. When `speak` is true, the LLM agent
publishes the generated greeting to the same MQTT TTS topic.

## Why Not Use the Prototype ZeroMQ Control Path

`voice-assistant-lite` proved the split-brain idea: Qwen runs on the laptop, and
Orange Pi can act as an audio/ROS2 edge node. For SmartLab's main control path,
device actions should go through Home Assistant, MQTT/ROS2 bridges, and safety
validators. ZeroMQ can remain useful for temporary audio capture experiments, but
it should not become the long-term authority for HA, door, or arm control.

## Safety Layer Roadmap

Before enabling mechanical devices, add a safety validator between the LLM agent
and the driver topics:

```text
LLM proposed tool -> policy validator -> safety node -> ROS2 driver
```

The validator must check:

- tool is explicitly enabled
- target device is whitelisted
- arm joint angles and workspace are within limits
- speed/force are below configured thresholds
- emergency stop is reachable and tested
- high-risk actions require confirmation

Until this exists, the LLM agent must reject arm, base, and door tools.
