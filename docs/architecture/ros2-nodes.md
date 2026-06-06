# ROS2 Node and Topic Design

## Node Map

Orange Pi 5 (ROS2 Master)
+-- face_detector        # Face detection + recognition (NPU)
+-- vision_processor    # Object detection / image analysis (NPU)
+-- mqtt_bridge          # MQTT <-> ROS2 bidirectional relay
+-- arm_driver           # Robot arm control (future, MoveIt2)
+-- ptz_driver           # Camera PTZ control (future)
+-- sensor_fusion        # Multi-sensor data fusion

4090 PC
+-- llm_agent            # LLM Agent with Function Calling

## Topic Design (Phase 1: std_msgs/String + JSON)

### Perception Topics (ROS2 -> MQTT)

| ROS2 Topic | MQTT Topic | Direction | Payload |
|------------|------------|-----------|--------|
| /face/detection | smartlab/face/detection | publish | name, confidence |
| /face/unknown | smartlab/face/unknown | publish | image_id |
| /sensor/temperature | smartlab/sensor/temperature | publish | value, unit |
| /arm/state | smartlab/arm/state | publish | joint angles, grip |
| /vision/detection | smartlab/vision/detection | publish | objects list |

### Control Topics (MQTT -> ROS2)

| MQTT Topic | ROS2 Topic | Direction | Payload |
|------------|------------|-----------|--------|
| smartlab/arm/command | /arm/command | subscribe | action, x, y, z |
| smartlab/camera/ptz | /camera/ptz | subscribe | pan, tilt, speed |
| smartlab/speech/tts | /speech/tts | subscribe | text |
| smartlab/ha/command | /ha/command | subscribe | domain, action, entity |

### LLM Agent Topics

| ROS2 Topic | Direction | Description |
|------------|-----------|-------------|
| /agent/command | subscribe | User voice/text input |
| /agent/response | publish | LLM text response |
| /agent/tool_call | publish | Structured tool call |
| /agent/tool_result | subscribe | Tool execution result |

## Message Strategy

Phase 1: std_msgs/String + JSON (fast prototyping, zero compile, easy MQTT passthrough)
Phase 2 (future): custom .msg files when interfaces stabilize
