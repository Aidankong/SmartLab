# ESPHome Lab Light Switch

Date: 2026-06-02

This note records the current ESP32 light switch deployment state.

## Goal

Use an ESPHome Wi-Fi node on an ESP32-C3 light-switch board as the lab light controller and expose the Home Assistant entity:

```text
switch.lab_light
```

The existing HA voice automations already call this entity.

## Current Hardware Detection

Windows currently sees the connected board as:

```text
USB-SERIAL CH340 (COM6)
USB VID:PID = 1A86:7523
```

The COM port can change after flashing or reconnecting the USB-UART adapter.
The board uses a CH340 USB-UART bridge.

## ESPHome Tooling

Installed locally on the Windows workstation:

```text
ESPHome: 2026.5.2
PlatformIO: 6.1.19
esptool: 5.2.0
Python: 3.11.9
```

## Repository Files

Main ESPHome config:

```text
esphome/lab-light-switch.yaml
```

Secrets example:

```text
esphome/secrets.example.yaml
```

Local ignored secrets file:

```text
esphome/secrets.yaml
```

`esphome/secrets.yaml` is intentionally ignored by `.gitignore`. Do not commit real Wi-Fi or OTA credentials.

## ESPHome Config Summary

Current safe baseline:

```text
device_name: smartlab-lab-light
friendly_name: Lab Light
board: esp32-c3-devkitm-1
relay_gpio: GPIO18
button_gpio: GPIO4
led_gpio: GPIO10 (documented only; not driven by current YAML)
static_ip: 192.168.50.60
gateway: 192.168.50.1
logger_uart: UART0
```

Components enabled:

```text
logger
api with encryption
ota
wifi + fallback AP
captive_portal
web_server on port 80
status binary sensor
GPIO relay switch named "Lab Light"
local active-low wall button toggles the relay
restart button
Wi-Fi signal and Wi-Fi info sensors
```

The current hardware is a one-gang ESP32-C3 zero-fire switch. Vendor mapping:

```text
1-gang relay: GPIO18, high = on, low = off
1-gang button: GPIO4, active low
panel LED: GPIO10
```

## Validation and Build

Configuration validation passed:

```bash
python -m esphome config esphome\lab-light-switch.yaml
```

Fresh validation on 2026-06-02 15:00 Asia/Shanghai also passed with ESPHome 2026.5.2.

Firmware build completed after the first long PlatformIO toolchain download. The first build was for generic `esp32dev`; the config was then migrated to ESP32-C3, validated successfully, and recompiled with the static IP configuration.

Built firmware files:

```text
esphome/.esphome/build/smartlab-lab-light/.pioenvs/smartlab-lab-light/firmware.bin
esphome/.esphome/build/smartlab-lab-light/.pioenvs/smartlab-lab-light/firmware.factory.bin
esphome/.esphome/build/smartlab-lab-light/.pioenvs/smartlab-lab-light/firmware.ota.bin
```

The latest successful ESP32-C3 compile included:

```text
board: esp32-c3-devkitm-1
relay_gpio: GPIO4
static_ip: 192.168.50.60
logger.hardware_uart: UART0
```

Fresh incremental compile on 2026-06-02 15:00 Asia/Shanghai succeeded:

```text
HARDWARE: ESP32C3 160MHz, 320KB RAM, 4MB Flash
RAM:   13.3% (used 43468 bytes from 327680 bytes)
Flash: 54.7% (used 1003880 bytes from 1835008 bytes)
Build path: esphome/.esphome/build/smartlab-lab-light
```

Fresh validation and compile after filling local Wi-Fi secrets succeeded on
2026-06-02 15:59 Asia/Shanghai:

```text
config_hash=0x1f304e09
RAM:   13.3% (used 43468 bytes from 327680 bytes)
Flash: 54.7% (used 1003880 bytes from 1835008 bytes)
factory image: firmware.factory.bin, 0x105300 bytes
```

After confirming the switch is a one-gang ESP32-C3 model, the YAML was updated
from the temporary GPIO4 relay assumption to the vendor mapping:

```text
relay_gpio: GPIO18
button_gpio: GPIO4
```

Fresh config validation and compile passed on 2026-06-02 16:50 Asia/Shanghai:

```text
config_hash=0x2cffe936
RAM:   13.3% (used 43612 bytes from 327680 bytes)
Flash: 54.8% (used 1006122 bytes from 1835008 bytes)
factory image: firmware.factory.bin, 0x105bc0 bytes
```

ESPHome warns that GPIO18 conflicts with the ESP32-C3 native USB-Serial-JTAG
interface. This is expected for this vendor board because GPIO18 is documented
as the relay output and the board exposes a separate UART programmer header.

Run a fresh compile before flashing if `esphome/secrets.yaml` or GPIO settings changed:

```bash
python -m esphome compile esphome\lab-light-switch.yaml
```

## Deployment Status

Manual flashing was completed on 2026-06-04 after resolving the UART boot-mode
wiring. The node was migrated to the ASUS lab Wi-Fi on 2026-06-06 by flashing
the rebuilt ESPHome firmware over USB serial `COM6`. The ESP32-C3 now boots from
SPI flash and exposes the expected ESPHome API and web server at the configured
static IP:

```text
Host: 192.168.50.60
API: 6053
Web server: 80
OTA: 3232
```

Live verification on 2026-06-06:

```text
esphome api: connected
name: smartlab-lab-light
friendly_name: Lab Light
mac_address: 24:EC:4A:EE:19:08
esphome_version: 2026.5.2
compilation_time: 2026-06-06 16:58:45 +0800
entities:
- BinarySensorInfo: Lab Light Online
- SensorInfo: Lab Light WiFi Signal
- SwitchInfo: Lab Light
- ButtonInfo: Lab Light Restart
- TextSensorInfo: Lab Light SSID
- TextSensorInfo: Lab Light MAC
- TextSensorInfo: Lab Light IP
```

State probe:

```text
Lab Light Online: true
Lab Light switch state: on
Wi-Fi SSID: ASUS_2.4
Lab Light IP: 192.168.50.60
```

Home Assistant integration was completed on 2026-06-04 in the running
`smartlab-homeassistant` Docker container on Orange Pi `192.168.50.55`.
The HA configuration entry was migrated to host `192.168.50.60` on 2026-06-06
and backed up before editing.

HA verification:

```text
config entry:
  domain: esphome
  title: Lab Light
  unique_id: 24:ec:4a:ee:19:08
  host: 192.168.50.60
  device_name: smartlab-lab-light

entity registry:
  switch.lab_light -> esphome

recorder state:
  switch.lab_light: unavailable -> on
```

## Home Assistant Chain

Current HA repository configuration already points the voice light controls at
the expected ESPHome entity:

```text
homeassistant/configuration.yaml
homeassistant/automations.yaml
services/llm_agent/config.py
```

Relevant checks passed on 2026-06-02:

```bash
python -m unittest homeassistant.tests.test_lab_light_automations homeassistant.tests.test_face_recognition_package services.tests.test_llm_agent
```

After adding the deployment helper and API inspection command, the broader local
check passed:

```bash
python -m unittest tools.tests.test_deploy_lab_light_esphome homeassistant.tests.test_lab_light_automations homeassistant.tests.test_face_recognition_package services.tests.test_llm_agent
```

Result:

```text
Ran 17 tests
OK
```

The checked contract is:

```text
voice_light_on  -> switch.turn_on  -> switch.lab_light
voice_light_off -> switch.turn_off -> switch.lab_light
LLM light tool  -> HA switch service -> switch.lab_light
```

## Deployment Helper

A local helper script now wraps the common ESPHome deployment checks:

```text
tools/deploy_lab_light_esphome.py
```

It is intentionally conservative:

- `check` reports missing/placeholder secret keys without printing secret values.
- `upload` refuses to run while required secrets still contain placeholders.
- `config`, `compile`, `upload`, and `logs` build the matching ESPHome commands for this node.
- `upload` runs a compile first so Wi-Fi secret changes cannot reuse a stale firmware image.
- `verify-network` checks the ESPHome API port after flashing.
- `inspect-api` reads ESPHome `device_info` and entity names without printing API keys.

Useful commands:

```bash
python tools\deploy_lab_light_esphome.py check
python tools\deploy_lab_light_esphome.py config
python tools\deploy_lab_light_esphome.py compile
python tools\deploy_lab_light_esphome.py upload --device COM6
python tools\deploy_lab_light_esphome.py verify-network --host 192.168.50.60 --port 6053
python tools\deploy_lab_light_esphome.py inspect-api --host 192.168.50.60 --port 6053
python tools\deploy_lab_light_esphome.py logs --device COM6
```

Current real `check` status:

```text
status: ready
```

Current network observations on 2026-06-06:

```text
192.168.50.60:6053 open
192.168.50.60:80 open
192.168.50.55:8123 open
Orange Pi neighbor entry for 192.168.50.60: 24:ec:4a:ee:19:08
```

Device identity is proven by encrypted ESPHome API:

```text
name: smartlab-lab-light
mac_address: 24:EC:4A:EE:19:08
SwitchInfo: Lab Light
```

## Current Status

Serial flashing, ESPHome API identity, and Home Assistant entity registration are
verified. The active HA switch entity is:

```text
switch.lab_light
```

The existing HA voice automations already target `switch.lab_light`, so the
entity registry now matches the automation contract. A live HA service-call
toggle was intentionally not run during verification to avoid changing the relay
state without operator confirmation.

Relay GPIO is confirmed by the ESP32-C3 one-gang vendor documentation:

```text
relay_gpio: GPIO18
button_gpio: GPIO4
```

## Next Commands

For read-only verification:

```bash
python -m esphome config esphome\lab-light-switch.yaml
python -m esphome compile esphome\lab-light-switch.yaml
python tools\deploy_lab_light_esphome.py inspect-api --host 192.168.50.60 --port 6053
```

For serial logs, use the current CH340 COM port shown by
`python -m serial.tools.list_ports -v`; the latest observed port is `COM6`:

```bash
python -m esphome logs esphome\lab-light-switch.yaml --device COM6
```

For HA-side verification on Orange Pi, inspect:

```text
/opt/smartlab-hub/homeassistant/config/.storage/core.config_entries
/opt/smartlab-hub/homeassistant/config/.storage/core.entity_registry
/opt/smartlab-hub/homeassistant/config/home-assistant_v2.db
```

## Safety Notes

- Do not connect ESP32 GPIO directly to 220V.
- Use only an isolated relay/contactactor control path.
- Keep relay output default off: `RESTORE_DEFAULT_OFF`.
- Confirm the relay GPIO on low-voltage bench power before connecting the strong-current side.
