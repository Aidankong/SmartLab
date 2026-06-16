# Phased Rollout Plan

## Phase 0: Verify Orange Pi 5 ROS2 Environment

- [ ] SSH into Orange Pi 5 (192.168.50.55, credentials handed over by the system owner; rotate during handover)
- [ ] Verify ROS2: ros2 --version, echo $ROS_DOMAIN_ID
- [ ] Set ROS_DOMAIN_ID=42 in ~/.bashrc
- [ ] Test: ros2 topic list, ros2 node list
- [ ] Verify DDS discovery between Orange Pi 5 and 4090 PC

## Phase 1: MQTT Bridge MVP

- [ ] Write bridge node (Python, rclpy + paho-mqtt)
- [ ] Deploy on Orange Pi 5
- [ ] Configure Mosquitto on Orange Pi 5 or Ubuntu PC
- [ ] Test bidirectional: publish MQTT -> receive ROS2 topic and vice versa
- [ ] Integrate with existing HA MQTT auto-discovery

## Phase 2: Face Recognition Migration

- [ ] Port face recognition from RK1126B to Orange Pi 5
- [ ] Use NPU acceleration (rknn-toolkit2 or ONNX Runtime)
- [ ] RK1126B keeps camera capture only, sends frames via MQTT/HTTP
- [ ] Orange Pi 5 publishes /face/detection via ROS2
- [ ] Bridge forwards to MQTT for HA consumption

## Phase 3: LLM Agent

- [ ] Install vLLM on 4090 PC
- [ ] Download Qwen2.5-32B-Instruct-AWQ
- [ ] Write LLM Agent ROS2 node
- [ ] Define Function Calling tools
- [ ] Connect voice pipeline: /agent/command from ASR, /agent/response to TTS
- [ ] End-to-end test: voice question -> LLM -> voice answer

## Phase 4: Robot Arm (Future)

- [ ] Select robot arm hardware
- [ ] Install MoveIt2 on Orange Pi 5
- [ ] Write arm driver ROS2 node
- [ ] Add arm tools to LLM Function Calling
- [ ] Safety validation node
- [ ] End-to-end: voice command -> LLM -> arm motion

## Phase 5: Drone Patrol (Future, Optional)

- [ ] Crazyflie 2.1+ hardware
- [ ] Lighthouse 2 positioning (2x SteamVR base stations)
- [ ] Offboard control node on Orange Pi 5
- [ ] LLM drone tools: patrol(), inspect(), return_home()
- [ ] Geofencing and safety limits

## Dependencies

Phase 0 (ROS2 env)
    |
    v
Phase 1 (MQTT Bridge)
    |
    +---> Phase 2 (Face on OPi5)
    |
    +---> Phase 3 (LLM Agent)
              |
              v
         Phase 4 (Robot Arm)
              |
              v
         Phase 5 (Drone, optional)
