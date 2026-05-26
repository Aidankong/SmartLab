# SmartLab 分阶段推进计划

## 当前目标

在物料逐步到货的情况下，先把 Ubuntu 中枢、RK1126B 边缘节点、语音播报、人脸识别和 WiFi 开发板灯控节点逐步打通。灯光控制不再使用 Zigbee 作为主链路；门禁自动/语音开门先列为待审批功能，系统优先保持本地局域网可用，避免依赖云端平台。

## 当前硬件状态

已到位：
- 正点原子 RK1126B：已刷入 Buildroot 2024.02，串口和 SSH 可登录，已通过 `RoboticLab` WiFi 接入局域网，固定地址为 `192.168.10.50`；当前已接入 C930e、LF02 蓝牙音响和人脸识别节点。
- TR1800 路由器：已作为本地局域网使用，`RoboticLab` WiFi 可用。

待就位：
- Ubuntu/HA 主机：后续运行 Home Assistant、Whisper、Piper、openWakeWord、MQTT，并接入 `RoboticLab` 局域网。
- 罗技 C930e：USB 摄像头，已接 RK1126B；视频设备为 `/dev/video52`，自带麦克风已作为语音输入测试通过。

在路上：
- LF02 蓝牙音响：已和 RK1126B 配对、信任并连接，作为语音播报输出。
- Zigbee USB 协调器：不再作为灯光主链路，可作为后续传感器或备用方案。
- Zigbee HA 开关：不再作为灯光主控。

详细物料状态见 `docs/hardware/materials-status.md`。

## 最终链路

语音控制：

```text
C930e 麦克风 -> RK1126B Wyoming Satellite -> Ubuntu Whisper -> HA Conversation
-> WiFi 灯控节点 -> 隔离继电器/接触器 -> 实验室灯
-> Piper TTS -> RK1126B -> 蓝牙音响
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
- 按 `docs/hardware/rk1126b-flash-linux.md` 刷 Linux。（已完成）
- 配 WiFi，确保 RK1126B 能接入 `RoboticLab` 局域网。（已完成，当前固定地址为 `192.168.10.50`）
- 待 Ubuntu/HA 主机到位后，确认 RK1126B 能 ping 通 Ubuntu。
- 复制 `rk1126b/` 目录到 RK1126B 的 `/opt/smartlab-rk1126b`，然后在该目录执行 `bash setup.sh`。
- 配对蓝牙音响。（已完成，LF02 通过 BlueZ `ConnectProfile` 方式稳定连接）
- 优先使用 C930e 麦克风，不再走板载麦克风作为默认输入。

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
- C930e 插 RK1126B USB。（已完成）
- 用 `v4l2-ctl --list-devices` 确认 `/dev/video*`。（已完成，视频设备为 `/dev/video52`）
- 用 `arecord -l` 找到 C930e 麦克风设备名。（已完成，ALSA 设备为 `plughw:1,0`）
- 修改 `rk1126b/wyoming-satellite/start.sh` 的运行环境变量，固定 `MIC_DEVICE` 到 C930e，避免默认设备变化。
- 用 OpenCV 抓图并完成在线人脸注册/识别验证。（已完成）

验收：
- 摄像头画面清晰，脸部占画面宽度建议不低于 120 像素。
- C930e 麦克风识别距离满足门口使用。
- 唤醒词和短命令可以稳定送到 HA。

## 阶段 3：WiFi 灯控节点设计和台架验证

目标：在 HA 主机到位前，先把灯光控制节点做成可独立测试的 WiFi 设备，后续由 HA 通过 MQTT 或 HTTP 接入。

动作：
- 选择 ESP32/ESP8266 或其他 WiFi 开发板。
- 开发板接入 `RoboticLab` WiFi。
- 先提供本地 HTTP 接口：`/status`、`/light/on`、`/light/off`、`/light/toggle`。
- 预留 MQTT 主题：`smartlab/lab_light/set` 和 `smartlab/lab_light/state`。
- 低压台架上用 LED 或万用表验证 GPIO、继电器控制逻辑。
- 强电控制必须使用隔离继电器/接触器，开发板 GPIO 只接低压控制侧。

验收：
- 没有 HA 时，可通过 HTTP 控制灯控节点开/关。
- 有 HA/MQTT 后，可映射为 `switch.lab_light`。
- 断外网时，局域网内仍可控制。

风险：
- 墙盒里如果只有火线进和灯控线，没有零线，开发板不适合直接塞进墙盒取电。
- 强电接线必须断电施工，并确认灯具端/接线盒/配电处是否有 L/N 和灯具火线输出。
- 必须使用隔离 AC-DC 电源，不使用电容降压。

## 阶段 4：HA 接入灯控节点

目标：保持 HA 自动化引用 `switch.lab_light`，底层实现由 WiFi 灯控节点提供。

动作：
- 如果使用 MQTT，将 WiFi 灯控节点配置为 MQTT switch，实体命名为 `switch.lab_light`。
- 如果先使用 HTTP，由 HA REST command 或 template switch 接入。
- 在 HA 手动点 `switch.lab_light`，确认开发板和继电器状态一致。
- 门禁逻辑先只保留配置草案，不启用。审批通过后由 HA 实现 2 秒点动：`switch.turn_on -> delay 2s -> switch.turn_off`。

验收：
- HA 手动控制 `switch.lab_light` 状态正常。
- 语音“开灯/关灯”能控制 `switch.lab_light`。
- 语音“开门”自动化默认关闭；审批通过后再启用并验证 2 秒点动。

风险：
- WiFi 灯控节点掉线时，HA 侧必须显示不可用或保持可诊断状态。
- 门禁墙上按钮可能是低压干接点，不一定能直接接普通强电继电器。上墙前必须确认原按钮两端电压和接线类型。

## 阶段 5：人脸识别上线

目标：先做播报，不做自动开门。

动作：
- 在 RK1126B 上启动 `smartlab-face` 服务。（已完成，HTTP 端口为 `5000`）
- 先用 OpenCV/Haar 回退验证摄像头轮询和 HA webhook。
- 已接入 OpenCV Zoo YuNet/SFace 模型；RKNN/NPU 加速保留为后续优化项。
- 用 `POST /api/register` 注册成员，配置每个人的 `greeting`。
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
- WiFi 灯控节点固定地址或 DHCP 绑定，安装在安全外壳内。
- 灯光和门禁控制节点上墙后逐项测试。
- 设置 Docker 和 systemd 服务开机自启。

验收：
- 断外网后，语音播报、人脸播报、灯光控制、开门控制仍可用。
- 重启 Ubuntu 后 HA 和语音服务恢复。
- 重启 RK1126B 后语音节点和人脸服务恢复。
- 连续运行 24 小时无明显掉线。

## 当前需要优先确认的问题

- 灯具端或接线盒位置是否能提供 L/N 和灯具火线输出。这个决定 WiFi 灯控节点安装位置。
- 门禁墙上按钮到底是干接点、12V、24V 还是 220V。这个决定是否使用干接点继电器模块。
- RK1126B 是 Buildroot 2024.02，不是标准 Ubuntu/Debian；当前 `setup.sh` 的 `apt-get` 路径需要后续按 BSP/离线依赖适配。
- HA 主机尚未就位，完整语音闭环需要等 HA、Whisper、Piper、openWakeWord 和 MQTT 服务上线后验证。
- HA 里的 TTS 输出路径：Piper 生成语音后，需要通过 Wyoming Satellite/媒体播放器实际送到蓝牙音响。
