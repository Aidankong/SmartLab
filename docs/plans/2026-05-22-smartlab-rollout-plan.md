# SmartLab 分阶段推进计划

## 当前目标

在物料逐步到货的情况下，先把 Ubuntu 中枢、RK1126B 边缘节点、语音播报、人脸识别和 Zigbee 灯光逐步打通。门禁自动/语音开门先列为待审批功能，系统优先保持本地局域网可用，避免依赖云端平台。

## 当前硬件状态

已到位：
- Ubuntu 电脑：运行 Home Assistant、Whisper、Piper、openWakeWord、MQTT。
- 正点原子 RK1126B：计划作为边缘节点，负责摄像头、麦克风、蓝牙音响、人脸识别和 Wyoming Satellite；当前缺 TF 卡，暂不能刷机。

在路上：
- TF 卡：用于 RK1126B 刷 Linux。
- 蓝牙音响：语音播报输出。
- Zigbee USB 协调器：插 Ubuntu，供 ZHA 使用。
- Zigbee HA 开关：灯光开关和门禁触发开关。

待取回：
- 罗技 C930e：USB 摄像头，后续接 RK1126B；摄像头自带麦克风，优先作为语音输入。
- TR1800 路由器：实验室局域网核心。

详细物料状态见 `docs/hardware/materials-status.md`。

## 最终链路

语音控制：

```text
C930e 麦克风 -> RK1126B Wyoming Satellite -> Ubuntu Whisper -> HA Conversation
-> ZHA -> Zigbee 灯光开关 -> Piper TTS -> RK1126B -> 蓝牙音响
```

人脸识别：

```text
C930e 视频 -> RK1126B 人脸识别 -> HA webhook -> Piper TTS -> RK1126B -> 蓝牙音响
```

注意：人脸识别只播报对应语音，不自动开门。开门相关自动化默认关闭，等领导确认后再启用。

## 阶段 0：无新物料时先完成

目标：把 Ubuntu 中枢和 HA 基础配置稳定下来。

动作：
- 访问 `http://localhost:8123` 完成 HA 初始账号和区域配置。
- 在 HA 中确认 Wyoming Whisper、Piper、openWakeWord 服务可添加到语音 Pipeline。
- 设置固定 IP，建议 Ubuntu 使用有线连接，地址固定为 `192.168.1.100` 或后续统一改配置。
- 确认 `docker compose ps` 中 HA、Whisper、Piper、openWakeWord、MQTT 均为 Running。

验收：
- HA 页面可访问。
- Piper 能在 HA 中作为 TTS 服务出现。
- Whisper 能在 HA 语音 Pipeline 中被选择。

## 阶段 1：RK1126B 可启动后

目标：先把 RK1126B 作为语音播放/采集节点跑通，不等 Zigbee。

动作：
- 按 `docs/hardware/rk1126b-flash-linux.md` 刷 Linux。
- 配 WiFi，确保 RK1126B 能 ping 通 Ubuntu。
- 复制 `rk1126b/` 目录到 RK1126B 的 `/opt/smartlab-rk1126b`，然后在该目录执行 `bash setup.sh`。
- 配对蓝牙音响。
- 先用板载麦克风跑通 Wyoming Satellite，再接 C930e 后改用 C930e 麦克风。

验收：
- RK1126B 上能列出音频设备：`arecord -l`。
- 蓝牙音响能播放测试音频。
- HA 中能看到 Wyoming Satellite 或能通过语音 Pipeline 触发播报。

风险：
- RK1126B 系统可能不是标准 Ubuntu/Debian，`apt` 和 Python 包安装可能需要按正点原子 BSP 调整。
- 蓝牙音频栈在嵌入式系统上可能不稳定，必要时先用有线/USB 音箱验证 TTS 链路。

## 阶段 2：C930e 到 RK1126B

目标：确认 C930e 的视频和麦克风都能被 RK1126B 稳定识别。

动作：
- C930e 插 RK1126B USB。
- 用 `v4l2-ctl --list-devices` 确认 `/dev/video*`。
- 用 `arecord -l` 找到 C930e 麦克风设备名。
- 修改 `rk1126b/wyoming-satellite/start.sh` 的运行环境变量，固定 `MIC_DEVICE` 到 C930e，避免默认设备变化。
- 用 OpenCV 或 `fswebcam` 抓一张图验证门口视角。

验收：
- 摄像头画面清晰，脸部占画面宽度建议不低于 120 像素。
- C930e 麦克风识别距离满足门口使用。
- 唤醒词和短命令可以稳定送到 HA。

## 阶段 3：Zigbee 协调器到货

目标：先只接协调器，不接强电开关。

动作：
- Zigbee USB 协调器插 Ubuntu。
- 用 `/dev/serial/by-id/` 确认稳定串口路径。
- 把 `docker-compose.yml` 中 Zigbee devices 映射打开，或直接在 HA host 模式下用 `/dev/serial/by-id/...` 配置 ZHA。
- 在 HA 里添加 ZHA 集成。

验收：
- ZHA 集成正常初始化。
- HA 能看到协调器设备。

风险：
- 不同协调器串口名不一样，不能硬编码示例路径，需要用实际 `by-id` 路径。

## 阶段 4：Zigbee 开关到货

目标：先桌面通电配对，再上墙。

动作：
- 灯光开关先临时供电配对，重命名实体为 `switch.lab_light`。
- 门禁开关先临时供电配对，重命名实体为 `switch.lab_door_lock`。
- 在 HA 手动点 `switch.lab_light` 和 `switch.lab_door_lock`，确认自动化实体名一致。
- 门禁逻辑先只保留配置草案，不启用。审批通过后由 HA 实现 2 秒点动：`switch.turn_on -> delay 2s -> switch.turn_off`。

验收：
- HA 手动控制两个开关状态正常。
- 语音“开灯/关灯”能控制 `switch.lab_light`。
- 语音“开门”自动化默认关闭；审批通过后再启用并验证 2 秒点动。

风险：
- 灯光开关有无零线决定型号，安装前必须断电并确认接线。
- 门禁墙上按钮可能是低压干接点，不一定能直接接普通 86 强电开关。上墙前必须确认原按钮两端电压和接线类型。

## 阶段 5：人脸识别上线

目标：先做播报，不做自动开门。

动作：
- 在 RK1126B 上启动 `smartlab-face` 服务。
- 先用 OpenCV/Haar 回退验证摄像头轮询和 HA webhook。
- 再接入 RKNN 模型做 NPU 加速。
- 用 `tools/register_face.py` 注册成员，配置每个人的 `greeting`。
- 陌生人照片保存在 RK1126B 的 `unknown_visitors`，后续用标注工具处理。

验收：
- 已知成员触发对应欢迎语。
- 陌生人触发陌生人播报和 HA 通知。
- 已知成员不会自动开门。

## 阶段 6：现场安装和稳定性测试

目标：从桌面测试转为实验室现场长期运行。

动作：
- Ubuntu 固定有线网络，RK1126B 固定 WiFi 地址或 DHCP 绑定。
- C930e 固定在门口合适高度，避免逆光。
- Zigbee 协调器用 USB 延长线远离电脑金属机箱和路由器。
- 灯光和门禁开关上墙后逐项测试。
- 设置 Docker 和 systemd 服务开机自启。

验收：
- 断外网后，语音播报、人脸播报、灯光控制、开门控制仍可用。
- 重启 Ubuntu 后 HA 和语音服务恢复。
- 重启 RK1126B 后语音节点和人脸服务恢复。
- 连续运行 24 小时无明显掉线。

## 当前需要优先确认的问题

- 门禁墙上按钮到底是干接点、12V、24V 还是 220V。这个决定 Zigbee 门禁开关是否能直接替换，还是需要 Zigbee 干接点继电器模块。
- RK1126B 的 Linux 发行版和包管理能力。它决定能否直接跑当前 Python 服务，还是要按 BSP 交叉编译/适配。
- C930e 接 RK1126B 后是否同时暴露视频和音频设备。
- HA 里的 TTS 输出路径：Piper 生成语音后，需要通过 Wyoming Satellite/媒体播放器实际送到蓝牙音响。
