# RK1126B 串口应急维护

当 RK1126B 的 WiFi、SSH 或 HA 链路不可用时，可以用 USB-TTL 串口进入板端 shell，再通过 SmartLab 串口维护上位机查看状态、修改 WiFi、重启模块和导出诊断。

## 接线和串口参数

- 串口：RK1126B 调试串口
- 默认端口：`COM7`
- 波特率：`1500000`
- 登录方式：先在串口控制台登录到 root shell，再运行 PC 端工具

PC 端工具不保存 root 密码。如果串口停在 `login:`，先用 MobaXterm 或其他串口终端登录一次。

## 安装 PC 依赖

```powershell
python -m pip install -r tools\requirements.txt
```

## 图形上位机

推荐现场优先使用图形上位机：

```powershell
python tools\smartlab_serial_gui.py --port COM7 --baud 1500000
```

如果蓝牙重连或诊断命令比较慢，可以加长等待时间：

```powershell
python tools\smartlab_serial_gui.py --port COM7 --baud 1500000 --command-timeout 60
```

界面包含：

- 连接：设置 COM 口和波特率，连接/断开串口。
- 状态：读取完整状态、WiFi 状态和服务状态。
- WiFi：写入 SSID、隐藏密码、固定 IP、网关、DNS，并可重启 WiFi。
- 服务：查看或重启 `audio`、`face`、`voice`、`all`。
- 参数：调整 LF02 音量、C930e 麦克风音量、采集增益、人脸阈值、轮询开关和 HA webhook。
- 人脸管理：通过 HTTP 优先、串口兜底查看已知/未知人脸事件、加载缩略图、把样本加入待提交队列并同步到 1126B 人脸库。
- 人脸管理页同时显示已注册人员清单；选中 unknown 事件后，可以直接“确认标为已有人员”或“确认新建人员”，也可以继续使用待提交队列批量同步。
- 诊断：一键读取 `diag` JSON，复制给开发侧排查。

上位机不保存 WiFi 密码。密码只通过当前串口会话发送到板端。

## WiFi 优先维护模式

RK1126B 当前推荐固定地址为 `192.168.10.50/24`，网关为 `192.168.10.1`。只要 1126B 已经连上同一局域网，并且 `smartlab-face` 的 HTTP API 正常，上位机即使没有连接串口，也可以通过默认地址 `http://192.168.10.50:5000` 执行以下操作：

- 读取完整状态：`GET /api/maintenance/status`
- 查看服务状态：`GET /api/maintenance/service/status?module=all`
- 重启 `audio`、`voice`、`face`、`all`：`POST /api/maintenance/service/restart`
- 人脸事件查看、缩略图加载和标注同步

仍然需要串口的操作：

- 写入或重启 WiFi 配置
- 修改音频、人脸识别、HA webhook 等持久参数
- 一键诊断导出
- WiFi/HTTP 完全不可用时的救援

原因是 WiFi 配置和关键参数一旦写错，HTTP 通道可能立刻断开；第一版保留串口作为这些操作的确认通道。

## 命令行兜底

查看板端状态：

```powershell
python tools\smartlab_serial_console.py --port COM7 --baud 1500000 status
```

进入菜单：

```powershell
python tools\smartlab_serial_console.py --port COM7 --baud 1500000 menu
```

查看 WiFi：

```powershell
python tools\smartlab_serial_console.py --port COM7 --baud 1500000 wifi-show
```

修改 WiFi。密码会隐藏输入，不会写入本仓库或本机日志：

```powershell
python tools\smartlab_serial_console.py --port COM7 --baud 1500000 wifi-set --ssid RoboticLab --ip 192.168.10.50/24 --gateway 192.168.10.1 --dns 192.168.10.1
```

重启 WiFi：

```powershell
python tools\smartlab_serial_console.py --port COM7 --baud 1500000 wifi-restart
```

重启音频：

```powershell
python tools\smartlab_serial_console.py --port COM7 --baud 1500000 service restart audio
```

重启人脸服务：

```powershell
python tools\smartlab_serial_console.py --port COM7 --baud 1500000 service restart face
```

## 板端命令

串口登录板端后也可以直接运行：

```sh
smartlabctl status --json
smartlabctl wifi show --json
smartlabctl wifi set --ssid RoboticLab --password '你的密码' --ip 192.168.10.50/24 --gateway 192.168.10.1 --dns 192.168.10.1 --json
smartlabctl wifi restart --json
smartlabctl service status all --json
smartlabctl service restart audio --json
smartlabctl audio set --sink-volume 130% --mic-volume 110% --capture 54 --json
smartlabctl face set --threshold 0.45 --poll 1 --poll-interval 1.0 --ha-webhook http://192.168.10.55:8123/api/webhook/face_detected --json
smartlabctl face events --status unknown --limit 20 --json
smartlabctl face people --json
smartlabctl face announcement show --json
smartlabctl face announcement set --known-text '欢迎回来' --unknown-enabled 1 --unknown-text '注意，检测到陌生人进入实验室' --json
smartlabctl face person-announcement set --person Aidan --text '欢迎回来，实验室已准备好' --json
smartlabctl face thumb --event-id <事件ID> --json
smartlabctl face annotate --event-id <事件ID> --action assign_existing --person Aidan --json
smartlabctl face annotate --event-id <事件ID> --action mark_false_positive --json
smartlabctl diag --json
```

所有 `--json` 输出都是单个 JSON 对象。输出会脱敏 `password`、`psk`、`token` 等字段。

## 人脸标注救援流程

无线正常时，在图形上位机“人脸管理”页直接使用默认 HTTP 地址 `http://192.168.10.50:5000`。无线异常但串口可用时，先连接串口，上位机会自动降级到 `smartlabctl face ...` 命令。

推荐流程：

1. 打开“人脸管理”，筛选 `unknown`。
2. 选择一条事件，必要时加载缩略图。
3. 选择已有人员或输入新人员名称。
4. 点击“标为已知/修正”“新建人员”“保持陌生人”或“删除样本”。
5. 标注先进入待提交队列，确认后点击“一键同步”。
6. 同步成功后，1126B 会把样本写入多样本人脸库；重启人脸服务后仍会加载这些样本。

注意：

- 人脸照片、embedding、本地缓存和导出文件不得提交到 Git。
- 本地缓存目录使用 `face-review-cache/` 或 `face-review-exports/`，已在 `.gitignore` 中忽略。
- 串口模式传图较慢，默认只拉缩略图；完整裁剪图优先通过 HTTP 查看。

### 误检过滤和非人脸标注

如果缩略图里出现门框、墙面或反光等“非人脸”，优先不要把它加入已知人员库。第一版处理方式：

- 板端默认把 YuNet 检测阈值提高到 `0.85`，并增加最小人脸尺寸、宽高比、亮度、清晰度质量门槛。
- 识别时不通过质量门槛的候选只出现在接口返回的 `filtered` 摘要里，不保存为人脸事件，也不会进入未知人员队列。
- 上位机“参数”页可以设置 `检测阈值`、`最小人脸`、`最小清晰度`、亮度上下限。
- 上位机“人脸管理”页可以把已经保存的误检事件标为 `false_positive`，这类事件不会加入样本库。

现场推荐起点：

```sh
smartlabctl face set --detector-threshold 0.88 --min-face-size 56 --brightness-min 10 --brightness-max 245 --json
smartlabctl face events --status false_positive --limit 20 --json
```

如果真实人脸漏检，再把 `--detector-threshold` 降到 `0.82` 或把 `--min-face-size` 降到 `48`。

## HA 播报链路

当前第一版播报链路不依赖 HA `media_player`：

1. RK1126B `smartlab-face` 识别人脸。
2. 人脸节点 POST 到 HA webhook：`/api/webhook/face_detected`。
3. HA 自动化发布 MQTT 到 `smartlab/alerts/tts`。
4. RK1126B `smartlab_mqtt_audio_bridge.py` 订阅 MQTT，优先用本地 Piper 中文音色生成语音，再通过 LF02 播放。

当前推荐音色：

- 语音包：`zh_CN-huayan-medium`
- 类型：普通话女声，Piper `medium` 质量
- 板端路径：`/opt/piper/voices/zh_CN-huayan-medium.onnx`
- 运行时：`/opt/piper/runtime/piper`

选择原因：这套音色在本地 1126B 上可运行，中文清晰度明显好于 `espeak`，模型体积约 60 MB，播报延迟对门口提示类场景可以接受。`smartlab_mqtt_audio_bridge.py` 默认 20 秒冷却同一类事件，避免人脸轮询时重复播报。

播报文案配置：

- 默认已知人员文案保存在 1126B：`/opt/smartlab-face/data/announcement_config.json`。
- 单个人员专属文案保存在人脸库 `known_faces/faces_meta.json` 的 `greeting` 字段。
- 识别到已知人员时，优先播该人员专属文案；没有专属文案时播默认欢迎语。
- 识别到陌生人时，如果“播报陌生人”关闭，仍记录事件和 HA 通知，但不会发布 MQTT TTS。
- 上位机“参数”页可以读取/应用全局播报配置；“人脸管理”页可以为选中人员更新专属播报。

常用检查命令：

```sh
smartlabctl service status face --json
smartlabctl service status voice --json
tail -80 /tmp/smartlab-face.log
tail -80 /tmp/smartlab-voice.log
```

## 故障恢复流程

1. 串口登录 RK1126B。
2. 在 PC 上运行 `status`，确认 WiFi、C930e、LF02、人脸服务和系统资源状态。
3. 如果 WiFi 错误，运行 `wifi-set` 写入新的 SSID、密码、固定 IP 和网关。
4. 运行 `wifi-restart`，等待输出里出现新的 IP。
5. 在 PC 上 ping `192.168.10.50`，确认恢复后再使用 SSH。
6. 如果只是音箱、人脸服务或播报桥异常，优先使用 `service restart audio`、`service restart face` 或 `service restart voice`。

## 文件位置

- 板端命令：`/usr/local/bin/smartlabctl`
- WiFi 配置：`/etc/wpa_supplicant.conf`
- WiFi 启动脚本：`/etc/init.d/S41smartlab-wifi`
- 音频参数：`/etc/smartlab/audio.env`
- 人脸参数：`/etc/smartlab/face.env`
- 播报参数：`/etc/smartlab/voice.env`
- 音频日志：`/tmp/smartlab-audio-init.log`
- 人脸日志：`/tmp/smartlab-face.log`
- 播报日志：`/tmp/smartlab-voice.log`
- Piper 运行时：`/opt/piper/runtime/`
- Piper 中文音色：`/opt/piper/voices/`
