# SmartLab Project Handover

整理日期：2026-06-11

HTML 版交接首页：`SmartLab_HANDOVER_OVERVIEW.html`

这个目录可以直接打包给接手人。它只保留当前接手、部署、排障最需要的文档、配置模板和源码快照；运行时账号、设备权限、现场数据库和本地缓存不放在压缩包里。

## 项目现状速览

SmartLab 是实验室本地离线智能化改造项目。当前主线已经形成四条可运维链路：

- Orange Pi 5 Plus：运行 Home Assistant、Mosquitto 和 SmartLab Web Console，当前地址 `192.168.50.55`。
- RK1126B：运行门口摄像头、人脸识别、语音采集和本地播报桥，当前地址 `192.168.50.50`。
- Qwen/Friday Agent 主机：运行 Ollama 和 `smartlab-llm-agent` HTTP API，当前地址 `192.168.50.66`。
- ESP32-C3 灯控节点：通过 ESPHome 接入 Home Assistant，当前地址 `192.168.50.60`，实体为 `switch.lab_light`。

日常入口：

```text
SmartLab Web Console: http://192.168.50.55:8088/
Home Assistant:       http://192.168.50.55:8123
Face API:             http://192.168.50.50:5000
Friday Agent:         http://192.168.50.66:8765
Ollama:               http://192.168.50.66:11434
ESPHome Lab Light:    192.168.50.60:6053
```

## 目录内容

- `docs/`：架构、硬件、RK1126B、Orange Pi、ESPHome、串口救援和历史方案文档。
- `services/homeassistant/`：Home Assistant 配置、灯光/人脸自动化、package 配置。
- `services/esphome/`：ESP32-C3 灯控 YAML 和 secrets 示例。
- `services/llm_agent/`：Friday/Qwen Agent 源码、service 文件、相关测试。
- `services/orange-pi-web-console/`：Web Console 后端、前端静态文件、systemd service 和测试。
- `services/rk1126b-face/`：RK1126B 人脸识别节点、init/service 文件、模型 fallback 和测试。
- `services/rk1126b-voice/`：RK1126B 语音采集、MQTT TTS 播报桥、音频初始化和测试。
- `services/rk1126b-maintenance/`：板端 `smartlabctl` 维护工具和测试。
- `host_tools/`：Windows/PC 端部署、串口、脸库和 Web Console 辅助工具。
- `references/`：项目根 README、协作说明、忽略规则和根 compose 文件。
- `validation_logs/`：交接包生成时的验证摘要。
- `FILE_MANIFEST.csv`：本交接目录内所有文件清单。

## 快速健康检查

在 Windows PowerShell 中：

```powershell
curl.exe http://192.168.50.55:8088/api/console/health
curl.exe http://192.168.50.50:5000/api/health
curl.exe http://192.168.50.66:8765/api/health
curl.exe http://192.168.50.66:11434/api/tags
python host_tools\tools\deploy_lab_light_esphome.py inspect-api --host 192.168.50.60 --port 6053
```

在 Orange Pi 上：

```sh
sudo systemctl status smartlab-web-console --no-pager
sudo docker ps
curl http://127.0.0.1:8088/api/console/health
```

在 RK1126B 上：

```sh
/etc/init.d/S92smartlab-face status
/etc/init.d/S93smartlab-voice status
tail -80 /tmp/smartlab-face.log
tail -80 /tmp/smartlab-voice.log
```

## 接手优先级

1. 现场打开 Web Console 和 Home Assistant，确认能访问。
2. 对照 `docs/hardware/orange-pi-face-hub.md` 确认 Web Console 代理到 RK1126B Face API。
3. 对照 `services/llm_agent/README.md` 确认 Friday Agent、Ollama、HA、MQTT 的运行时环境。
4. 对照 `docs/hardware/esphome-lab-light-switch.md` 确认 ESPHome 灯控实体 `switch.lab_light` 在线。
5. 对照 `docs/hardware/rk1126b-serial-maintenance.md` 准备串口救援路径。
6. 接手运行账号、设备权限和现场私有数据后，统一轮换共享密码和管理 token。

## 未整体放入压缩包的资料

- Home Assistant `.storage`、数据库、日志和备份。
- `/etc/smartlab/*.env` 运行时环境文件。
- ESPHome 本地 secrets 和 `.esphome` 编译缓存。
- 人脸照片、embedding、事件导出、浏览器截图缓存、临时音频。
- Wake-word/ASR/Piper 模型缓存和第三方下载包。

这些资料如果接手人确实需要继续使用，应从现场设备或管理员处单独交接；不要把真实运行值写回本目录。
