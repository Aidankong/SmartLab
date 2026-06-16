# Hardware and Network Topology

## Hardware Inventory

| Device | SoC | OS | IP | Role |
|--------|-----|----|----|------|
| Orange Pi 5 Plus | RK3588S (4xA76+4xA53, 6TOPS NPU) | Ubuntu 22.04 Jammy, kernel 5.10-rt89 | 192.168.50.55 | ROS2 Master + Vision |
| RK1126B | Cortex-A7 | Buildroot 2024.02 | 192.168.50.50 | Sensor terminal |
| 4090 PC | x86_64 + RTX 4090 | Windows 11 | TBD (wired) | LLM Agent |
| Ubuntu PC (HA) | x86_64 | Ubuntu Server | TBD (wired) | HA + Voice + MQTT |
| ASUS RT-AC66U_B1 Router | - | - | 192.168.50.1 | ASUS_2.4 WiFi AP |
| WiFi Light Node | ESP32 | - | DHCP | Light control |

## Network Topology

```
                  ASUS_2.4 WiFi (192.168.50.0/24)
                  +-----------------------------+
                  |         ASUS RT-AC66U_B1 Router       |
                  |        192.168.50.1         |
                  +--+------+------+------+-----+
                     |      |      |      |
                     v      v      v      v
                OrangePi  RK1126B  4090PC  UbuntuPC
                .55       .50      wired  wired

                ROS2 DDS domain 42 across OrangePi + 4090PC
                MQTT on Mosquitto (Ubuntu PC or Orange Pi)
```

## Orange Pi 5 Details

- Hostname: orangepi5plus
- Kernel: 5.10.160-rt89-rockchip-rk3588 (PREEMPT_RT for real-time)
- WiFi: wlP2p33s0 (connected, 192.168.50.55)
- Ethernet: enP3p49s0 and enP4p65s0 (both DOWN, not connected)
- wlan1: second WiFi interface (DOWN)
- Docker: installed (docker0 bridge at 172.17.0.1)
- Serial debug: UART at 1500000 baud (accessible via COM7 on Windows)
- Access: SSH orangepi@192.168.50.55 (credentials handed over by the system owner; rotate during handover)

## DDS Network Configuration

All ROS2 nodes must share the same domain ID:

```bash
export ROS_DOMAIN_ID=42
```

If multicast is blocked on the router, configure static peers:

```bash
export FASTRTPS_DEFAULT_PROFILES_FILE=/path/to/profiles.xml
```
