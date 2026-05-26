# SmartLab 后续开发方向设计

## 背景

当前 SmartLab 已完成 RK1126B 刷机、串口/SSH 登录、`RoboticLab` WiFi 接入、固定地址 `192.168.10.50`、C930e 视频/麦克风识别、LF02 蓝牙音箱连接、人脸识别 HTTP 节点和成员注册验证。Ubuntu/HA 主机尚未就位，灯光控制方案已从 Zigbee 改为 WiFi 开发板加隔离执行器。

## 推荐架构

采用 HA 中心化架构：

```text
C930e / LF02 / face node / voice satellite
        -> RK1126B edge node
        -> RoboticLab LAN
        -> Home Assistant + MQTT + Assist pipeline
        -> WiFi light switch node
        -> isolated relay/contactor
        -> lab light
```

RK1126B 负责门口边缘能力，包括视频、人脸、麦克风、蓝牙播报和后续 Wyoming Satellite。Home Assistant 负责状态编排、语音 Pipeline、自动化和设备实体。WiFi 灯控开发板只负责安全执行开关动作，并通过 HTTP/MQTT 暴露状态。

## 阶段规划

1. 固化 RK1126B 节点：把 WiFi、C930e、人脸服务、LF02 音频初始化做成可重启恢复的现场配置，并同步 GitHub。
2. 做语音节点 MVP：优先复用 Wyoming Satellite/HA Assist，不自研完整 ASR/TTS 链路；HA 主机未就位前先保留本地录放音验证脚本。
3. HA 主机接入：上线 Home Assistant、MQTT、Whisper、Piper、openWakeWord，并把人脸事件、语音命令和播报链路接起来。
4. WiFi 灯控开发板台架验证：先实现本地 HTTP 控制和 MQTT 预留，再用低压 LED/继电器台架测试，最后才接入强电。
5. 现场稳定性测试：覆盖断电、断网、路由器重启、RK1126B 重启、蓝牙断连、HA 重启和 24 小时连续运行。

## 近期验收标准

- RK1126B 重启后仍能通过 `192.168.10.50` SSH 和访问 `http://192.168.10.50:5000/api/health`。
- `/api/health` 显示 C930e、人脸检测和识别后端可用。
- LF02 自动连接为默认输出，C930e 麦克风为默认输入。
- 本地测试音能通过 LF02 播放，C930e 录音可回放。
- 当前人脸与音频相关代码、脚本和文档同步到 GitHub，且不包含 WiFi 密码、HA token 或临时下载文件。

## 风险与边界

- RK1126B 是 Buildroot，不是标准 Ubuntu/Debian；依赖安装需要按板端现有 OpenCV、NumPy、PulseAudio、BlueZ 能力适配。
- `RoboticLab` 当前可作为本地局域网使用，但完整 HA Assist 语音闭环依赖 HA 主机就位。
- 灯控开发板不得直接把 GPIO、非隔离电源或裸露低压线接入 220V；强电接入必须先完成低压台架验证，并使用隔离电源、隔离继电器/接触器和阻燃外壳。
- 人脸识别只用于欢迎播报和通知，不自动开门；门禁动作继续保持待审批状态。

## 推荐下一步

先完成“RK1126B 稳定化 + 当前进展同步 GitHub”，再启动 HA 主机接入。灯控开发板可同步做方案和低压台架，但不上强电，直到 HA 和基础控制链路都稳定。
