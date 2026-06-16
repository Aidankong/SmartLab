# MQTT-ROS2 Bridge Design

## Architecture

ROS2 DDS                          MQTT (Mosquitto)
+----------+                      +----------+
| /face/*   |                      | smartlab/* |
| /arm/*    |   Bridge (OPi5)     |            |
| /sensor/* |<===================>|            |
| /camera/* |   bidirectional     |            |
| /speech/* |   relay             |            |
+----------+                      +----------+

## Bridge Implementation

A single Python ROS2 node that:
1. Subscribes to ROS2 topics -> publishes to MQTT (ROS2->MQTT)
2. Subscribes to MQTT topics -> publishes to ROS2 (MQTT->ROS2)

Since we use std_msgs/String + JSON, no message conversion needed.
The JSON string passes through directly.

## Topic Mapping Table

| ROS2 Topic | MQTT Topic | Direction |
|------------|------------|-----------|
| /face/detection | smartlab/face/detection | ROS2->MQTT |
| /face/unknown | smartlab/face/unknown | ROS2->MQTT |
| /sensor/temperature | smartlab/sensor/temperature | ROS2->MQTT |
| /arm/state | smartlab/arm/state | ROS2->MQTT |
| /vision/detection | smartlab/vision/detection | ROS2->MQTT |
| /arm/command | smartlab/arm/command | MQTT->ROS2 |
| /camera/ptz | smartlab/camera/ptz | MQTT->ROS2 |
| /speech/tts | smartlab/speech/tts | MQTT->ROS2 |
| /ha/command | smartlab/ha/command | MQTT->ROS2 |

## QoS Strategy

- Sensor data (face, temperature): MQTT QoS 0 (some loss OK, high frequency)
- Control commands (arm, light, door): MQTT QoS 1 (must arrive)
- Retain: state topics use retain=true (new subscribers get last known state)
- Will: each device registers a will message for offline detection

## Deployment

Runs on Orange Pi 5 as a systemd service.
Dependencies: rclpy, paho-mqtt

## Data Flow Example

1. RK1126B detects face -> MQTT publish smartlab/face/detection
2. Bridge receives MQTT -> converts to ROS2 String msg
3. Bridge publishes to /face/detection on ROS2 DDS
4. LLM Agent subscribes to /face/detection -> reasons -> calls tools
5. LLM publishes to /speech/tts on ROS2 DDS
6. Bridge subscribes to /speech/tts -> publishes to smartlab/speech/tts
7. RK1126B subscribes to smartlab/speech/tts -> TTS -> speaker
