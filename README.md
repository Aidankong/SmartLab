# SmartLab

本仓库用于实验室本地离线智能化改造。当前方案以 Ubuntu 电脑作为 Home Assistant 中枢，RK1126B 作为门口边缘节点，Zigbee/ZHA 作为灯光和后续门禁控制链路。

## 当前架构

- Ubuntu：Home Assistant、MQTT、Whisper、Piper、openWakeWord。
- RK1126B：C930e 摄像头/麦克风、蓝牙音响、Wyoming Satellite、人脸识别服务。
- Zigbee：USB 协调器接入 Ubuntu，ZHA 管理灯光开关。
- 门禁：自动/语音开门功能目前为待审批状态，默认关闭。

## 关键文档

- 分阶段推进计划：`docs/plans/2026-05-22-smartlab-rollout-plan.md`
- 物料清单与状态：`docs/hardware/materials-status.md`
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
