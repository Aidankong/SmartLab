# RK1126B 刷写 Linux 系统

## 前提

正点原子 ATK-DLRV1126B 基于 RV1126 芯片，是带 Linux 资料包的版本。注意：正点原子有两款 — **ATK-DLRV1126B**（带"D"是 Linux 版）和 ATK-RK1126B。当前项目按 **ATK-DLRV1126B** 准备，下载资料时不要选错板型。

TF 卡只用于制作官方 Linux 启动/烧写卡，不能直接把本仓库烧录进去。本仓库的 `rk1126b/` 服务需要在板子刷好 Linux、能 SSH 登录后再复制并安装。

## 第一步：下载官方资料

正点原子资料下载中心：

- RV1126B Linux开发板：http://www.openedv.com/docs/boards/arm-linux/RV1126B%20Linux.html
- RV1126B Linux核心板：http://www.openedv.com/docs/boards/arm-linux/RV1126B%20Linuxhxb.html

官方网盘入口：

- 开发板资料盘：https://pan.baidu.com/s/19LFDWw4NwikkdH8neFWVJA?pwd=bpmv ，提取码：`bpmv`
- 核心板资料盘：https://pan.baidu.com/s/1fqTMn8ByFNBNW_KFF0nNBg?pwd=b46m ，提取码：`b46m`
- 工具盘：https://pan.baidu.com/s/1HPjMir4PdoJxXg_csjJwEA?pwd=egcj ，提取码：`egcj`

如果你手上是完整开发板，优先看“开发板资料盘”；如果只有核心板/自制底板，才看“核心板资料盘”。

需要下载：
1. **镜像/固件包** — 预编译好的 Linux 系统镜像
2. **烧写工具** — SD_Firmware_Tool 或 RKDevTool
3. **USB 驱动** — RK USB 驱动（Windows 烧写时需要）

论坛资料帖：http://47.111.11.73/thread-340146-1-1.html

## 第二步：选择烧写方式

### 方式一：SD 卡烧写（推荐，最简单）

**适用：** 首次刷机、没有 USB 调试线

1. 准备一张 8GB+ MicroSD 卡
2. 在 Windows 电脑上运行 `SD_Firmware_Tool`
3. 选择 SD 卡设备
4. 勾选"SD 启动"
5. 选择固件文件（.img 格式）
6. 点击"开始创建"
7. 等待完成后，将 SD 卡插入 RK1126B
8. 板子上电，自动从 SD 卡启动并烧写到 eMMC/spi-nand
9. 烧写完成后断电，拔出 SD 卡，再次上电即可

### 方式二：USB 烧写（适合后续更新固件）

**适用：** 已有 Linux 系统，需要更新

1. Windows 安装 RK USB 驱动
2. 运行 `RKDevTool`（瑞芯微官方烧写工具）
3. RK1126B 进入 Maskrom 模式：
   - 按住板子上的 Recovery 键
   - 短按 Reset 键
   - 松开 Recovery 键
4. USB OTG 口连接电脑
5. RKDevTool 识别到设备后，选择固件分区烧写
6. 点击"执行"开始烧写

## 第三步：首次启动

1. 接上串口调试线（USB转TTL），波特率 **1500000**
   - 如果没有串口线，接显示器 + 键盘也可以
2. 上电启动，等待 Linux 启动完成
3. 默认用户名/密码：`root` / 无密码 或 `root` / `root`（看固件版本）
4. 登录后配置 WiFi：
```bash
# 查看无线网卡
ifconfig -a
iwconfig

# 连接 WiFi（使用 wpa_supplicant 或 nmcli）
nmcli dev wifi connect "你的WiFi名" password "你的密码"
# 或
wpa_passphrase "你的WiFi名" "你的密码" > /etc/wpa_supplicant.conf
wpa_supplicant -i wlan0 -c /etc/wpa_supplicant.conf -B
udhcpc -i wlan0
```

5. 确认网络连通：
```bash
ping 192.168.1.100  # ping Ubuntu 中枢
```

## 第四步：配置 SSH（方便后续远程操作）

```bash
# 启动 SSH 服务
systemctl start sshd
systemctl enable sshd

# 查看 IP 地址
ip addr show
```

之后就可以从 Ubuntu 机器 SSH 过去操作：
```bash
ssh root@<rk1126b-ip>
```

## 第五步：安装 SmartLab 服务

登录 RK1126B 后，把本仓库里的 `rk1126b/` 目录复制到板子，再执行里面的 `setup.sh`：
```bash
# 从 Ubuntu 机器 SCP 传输文件
scp -r /home/luxsan_aard/SmartLab/rk1126b root@<rk1126b-ip>:/opt/smartlab-rk1126b

# SSH 到 RK1126B
ssh root@<rk1126b-ip>

# 执行初始化
cd /opt/smartlab-rk1126b
bash setup.sh
```

## 串口调试线接线（如果需要）

```
USB转TTL模块    RK1126B 调试串口
  GND    →        GND
  TXD    →        RXD
  RXD    →        TXD
  VCC    →        不接（板子独立供电）

⚠️ 波特率：1500000（不是常用的 115200）
```

## 参考资料

- [B站视频教程（必看）](https://www.bilibili.com/video/BV1nA411D7Hz/)
- [正点原子 RV1126 开发环境搭建](https://blog.csdn.net/weixin_55796564/article/details/128849784)
- [正点原子官方资料下载](http://www.openedv.com/docs/boards/arm-linux/RV1126%20Linuxhxb.html)
- [正点原子论坛瑞芯微专区](http://47.111.11.73/forum-277-1.html)
