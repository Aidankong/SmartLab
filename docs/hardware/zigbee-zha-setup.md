# Zigbee + ZHA 设备接入指南

## 1. Zigbee USB 协调器

**推荐：Sonoff Zigbee 3.0 USB Dongle Plus（CC2652P 芯片）**

- 淘宝搜索：`Sonoff Zigbee 3.0 USB Dongle Plus CC2652P`
- 价格：约 ¥70
- 社区兼容性最好，HA 原生支持

**备选：**
- 海思 HLK-SZ120（¥50，便宜够用）
- SLZB-06（¥120，支持 PoE 以太网）

## 2. 插入 Ubuntu 机器

```bash
# 插入 USB 协调器后确认设备
ls /dev/serial/by-id/
# 应显示类似：usb-ITead_Sonoff_Zigbee_3.0_USB_Dongle_Plus_xxx-if00-port0

# 确认用户有串口权限
sudo usermod -aG dialout $USER
# 重新登录生效
```

## 3. HA 中配置 ZHA

```
1. Settings > Devices & Services > Add Integration
2. 搜索 "ZHA" (Zigbee Home Automation)
3. 选择串口路径：/dev/serial/by-id/usb-ITead_Sonoff_xxx
4. 等待协调器初始化完成
5. 完成后 ZHA 集成出现在设备列表中
```

ZHA 是 HA 内置集成，无需安装 HACS 或额外插件。

## 4. 配对 Zigbee 设备

### 灯光开关配对

```
1. 安装好 Zigbee 开关（替换原有面板，接线同 WiFi 版）
2. 给开关通电
3. HA 中：Settings > Devices & Services > ZHA > Configure > Add Device
4. 同时按住开关按钮 5-10 秒进入配对模式（指示灯闪烁）
5. HA 自动发现并添加
6. 实体自动命名：switch.xxx_xxx（可在 ZHA 中改名）
```

### 门禁开关配对

```
1. 同上操作
2. 配对成功后重命名为 switch.lab_door_lock
3. 不依赖设备端"点动模式"，由 HA 自动化实现：打开 2 秒后自动关闭
4. 实体：switch.xxx_xxx
```

### 配对技巧

- 配对时协调器和设备距离尽量近（< 3m）
- 配对成功后会自动建立 Mesh 网络，之后距离可以更远
- Zigbee 设备越少时先配对距离近的，后续设备通过前面的中继扩展覆盖

## 5. 在 HA 中重命名实体

配对后在 ZHA 设备页面重命名，便于自动化引用：

| 设备 | 建议名称 | 实体 ID |
|------|---------|---------|
| 灯光开关 | 实验室灯 | switch.lab_light |
| 门禁开关 | 实验室门锁 | switch.lab_door_lock |

重命名后自动化的 entity_id 也要同步更新。
