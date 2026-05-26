# SmartLab

本仓库用于实验室本地离线智能化改造。当前方案以 Ubuntu 电脑作为 Home Assistant 中枢，RK1126B 作为门口边缘节点，WiFi 开发板灯控节点作为灯光控制链路。

## 当前架构

- Ubuntu/HA 主机：规划运行 Home Assistant、MQTT、Whisper、Piper、openWakeWord；当前主机尚未就位。
- RK1126B：C930e 摄像头/麦克风、LF02 蓝牙音响、Wyoming Satellite、人脸识别服务；已通过 `RoboticLab` WiFi 接入局域网，当前固定地址为 `192.168.10.50`。
- 灯光：改为 WiFi 开发板 + 隔离继电器/接触器，由 HA 通过 MQTT 或 HTTP 控制。
- 门禁：自动/语音开门功能目前为待审批状态，默认关闭。

## 关键文档

- 分阶段推进计划：`docs/plans/2026-05-22-smartlab-rollout-plan.md`
- 物料清单与状态：`docs/hardware/materials-status.md`
- WiFi 灯控节点设计：`docs/hardware/wifi-light-switch-node.md`
- RK1126B 人脸节点：`rk1126b/face-recognition/README.md`
- RK1126B 蓝牙音频：`rk1126b/bluetooth-audio/README.md`
- RK1126B 串口应急维护/上位机：`docs/hardware/rk1126b-serial-maintenance.md`
- Zigbee/ZHA 接入：`docs/hardware/zigbee-zha-setup.md`
- RK1126B 刷机：`docs/hardware/rk1126b-flash-linux.md`
- Roboflow Supervision 评估：`docs/plans/2026-05-22-supervision-evaluation.md`

## 启动中枢服务

```bash
docker compose up -d
```

Home Assistant 默认访问地址：

```text
http://localhost:8123
```
