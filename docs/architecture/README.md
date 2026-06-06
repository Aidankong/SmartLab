# SmartLab - Environment as a Robot

## Core Concept

The entire lab is a **Spatial Agent**. Cameras, speakers, robot arms, lights, and doors
are all organs of this spatial robot, orchestrated by ROS2.

| Traditional Smart Home | Environment as a Robot |
|-----------------------|----------------------|
| HA as hub, devices flat | ROS2 robot hub + HA environment |
| Lights, switches, sensors | Robot arms, PTZ, mobile bases |
| No spatial awareness | tf2 coordinates, spatial relationships |
| Rule engine automation | LLM Agent intelligent decisions |

## Three-Layer Architecture

```
Layer 3 - AI Decision (4090 PC)
  Local LLM (Qwen-32B + vLLM)
  LLM Agent Node (Function Calling)
  Role: NLU -> task planning -> tool calls -> command execution

Layer 2 - Robot Execution (Orange Pi 5)
  ROS2 DDS Master
  Face recognition (YuNet + SFace, NPU)
  MQTT-ROS2 Bridge
  Arm driver (MoveIt2, future)
  Role: robot control, vision, translation, sensor collection

Layer 1 - Sensor Terminal (RK1126B)
  C930e camera + mic + Bluetooth speaker
  Wyoming Satellite (voice)
  Role: sensor collection, audio, lightweight preprocessing

Environment Layer (Ubuntu PC running HA)
  HA + Whisper + Piper + openWakeWord + Mosquitto
  Role: lights, door, voice pipeline, smart home
```

## Node Responsibilities

| Node | Role | Protocol | Runs |
|------|------|----------|------|
| 4090 PC | Brain | ROS2 DDS | Qwen-32B, LLM Agent, Function Calling |
| Orange Pi 5 | Torso | ROS2 DDS + MQTT | ROS2 Master, face/vision, Bridge, arm driver |
| RK1126B | Senses | MQTT/HTTP | Camera, voice, lightweight preprocessing |
| Ubuntu PC (HA) | Environment | MQTT | HA, Whisper, Piper, lights, door |

## Communication Protocols

| Protocol | Purpose | Nodes |
|----------|---------|-------|
| ROS2 DDS | Real-time robot communication | 4090 PC, Orange Pi 5, future robots |
| MQTT | IoT device message bus | RK1126B, Orange Pi 5 Bridge, HA, light nodes |
| Bridge | ROS2-MQTT translation | Dual-subscribe relay on Orange Pi 5 |

## Key Design Decisions

- HA is NOT replaced: HA excels at smart home, ROS2 handles robotics
- RK1126B does NOT run ROS2: Cortex-A7 + Buildroot too limited, uses MQTT
- Bridge runs on Orange Pi 5: sits in both DDS and MQTT networks
- msg strategy: String+JSON first, custom msgs when interfaces stabilize

## Related Documents

- [hardware-topology.md](hardware-topology.md)
- [ros2-nodes.md](ros2-nodes.md)
- [mqtt-bridge.md](mqtt-bridge.md)
- [llm-agent.md](llm-agent.md)
- [rollout.md](rollout.md)
