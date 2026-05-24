# RK1126B 蓝牙音频配置

## 1. 配对蓝牙音响

```bash
# 启动蓝牙控制台
bluetoothctl

# 执行以下命令
power on
agent on
default-agent
scan on
# 找到你的音响 MAC 地址后：
pair XX:XX:XX:XX:XX:XX
connect XX:XX:XX:XX:XX:XX
trust XX:XX:XX:XX:XX:XX
scan off
exit
```

## 2. 配置 PulseAudio 使用蓝牙

```bash
# 确认蓝牙音响已连接
pactl list sinks short

# 设置蓝牙音响为默认输出
pactl set-default-sink <bluez_sink_name>

# 测试音频输出
paplay /usr/share/sounds/alsa/Front_Center.wav
```

## 3. 配置板载麦克风

```bash
# 列出音频输入设备
arecord -l

# 测试录音（板载 MIC 通常是 hw:0,0 或 default）
arecord -D hw:0,0 -r 16000 -c 1 -f S16_LE -t wav test.wav
# 录几秒后 Ctrl+C 停止

# 播放测试
aplay test.wav
```

## 4. 自动重连蓝牙音响

```bash
# 创建 systemd 服务开机自动连接
sudo tee /etc/systemd/system/bt-speaker.service << 'EOF'
[Unit]
Description=Connect Bluetooth Speaker
After=bluetooth.service
Requires=bluetooth.service

[Service]
Type=oneshot
ExecStart=/usr/bin/bluetoothctl connect XX:XX:XX:XX:XX:XX
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF

# 替换 XX:XX:XX:XX:XX:XX 为你的音响 MAC
sudo systemctl daemon-reload
sudo systemctl enable bt-speaker.service
```

## 5. 音频设备名称

配置 Wyoming Satellite 时需要用到：

```bash
# 查看输入设备（麦克风）
pactl list sources short
# 板载 MIC 通常是: alsa_input.platform-sound.xxx

# 查看输出设备（音响）
pactl list sinks short
# 蓝牙音响通常是: bluez_output.XX_XX_XX_XX_XX_XX
```

将设备名称填入 `wyoming-satellite/start.sh` 中的 MIC_DEVICE 和 SPEAKER_DEVICE。
