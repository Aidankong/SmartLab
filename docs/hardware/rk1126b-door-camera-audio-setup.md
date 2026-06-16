# RK1126B Door Camera and Audio Setup

Date: 2026-06-02

This note records the current RK1126B state after the lab door deployment. It is intended as a handoff for future Codex threads.

## Current Status

- Device: `ATK-DLRV1126B`
- OS: Buildroot 2024.02
- Primary network path: Wi-Fi on `wlan0`
- SSH endpoint: `root@192.168.50.50`
- Password: intentionally not stored in this repository; use the temporary lab credential shared in the thread.
- Door camera: online and corrected to upright orientation through software rotation.
- Microphone: board audio capture works after ES8390 mixer tuning.
- Speaker: board audio playback works; speaker-to-mic acoustic loopback was verified.

## Network

The wired link was unplugged after configuration. Wireless remains the management path.

Expected runtime state:

```text
eth0   DOWN
wlan0  UP 192.168.50.50/24 fe80::de84:3ff:fecb:2328/64
route  default via 192.168.50.1 dev wlan0
DNS    192.168.50.1, 223.5.5.5
SSID   ASUS_2.4
```

Validation already completed from the Windows workstation:

```text
192.168.50.44 -> 192.168.50.50 ping: 3/3 success, 0% loss
192.168.50.44 -> 192.168.50.50:22 SSH banner: OpenSSH_9.6
1126 -> 192.168.50.1 ping: success
1126 -> 192.168.50.44 ping: success
1126 -> 223.5.5.5 ping: success
1126 DNS lookup: success
```

Remote files changed on the RK1126B:

```text
/etc/init.d/S90smartlab-wifi
/etc/init.d/smartlab-wifi.S41.bak-20260602-131359
```

The new Wi-Fi init script runs after connman and forces the stable lab address:

```text
wlan0 = 192.168.50.50/24
gateway = 192.168.50.1
DNS = 192.168.50.1, 223.5.5.5
```

## Door Camera

USB camera detected:

```text
USB ID: 32e4:0335
Name: 5MP USB Camera
Driver: uvcvideo
Main capture node: /dev/video52
Metadata node: /dev/video53
Stable by-id node: /dev/v4l/by-id/usb-5MP_USB_Camera_5MP_USB_Camera_01.00.00-video-index0
```

The camera is physically mounted upside down. The UVC device has no hardware flip or rotate control, so the software pipeline uses `hflip,vflip`, equivalent to 180 degree rotation.

Current door view:

![RK1126B door view](assets/rk1126b-door-view-2026-06-02.jpg)

Remote files added on the RK1126B:

```text
/etc/init.d/S91smartlab-camera
/opt/smartlab-vision/capture-door-frame.sh
/etc/smartlab/camera.env
```

Camera exposure settings persisted by `/etc/init.d/S91smartlab-camera`:

```text
auto_exposure=1
exposure_time_absolute=500
gain=60
brightness=0
contrast=18
backlight_compensation=16
sharpness=2
power_line_frequency=1
white_balance_automatic=1
saturation=62
gamma=100
```

These settings reduced high-highlight saturation from about 39% to about 5.3% on the door scene.

Use this helper for future captures so orientation and warm-up frames are handled consistently:

```bash
. /etc/smartlab/camera.env
/opt/smartlab-vision/capture-door-frame.sh /tmp/smartlab_door_latest.jpg
```

Equivalent raw ffmpeg pipeline:

```bash
ffmpeg -v warning -y \
  -f v4l2 -input_format mjpeg -video_size 1280x720 -framerate 10 -i /dev/video52 \
  -vf hflip,vflip -frames:v 8 -q:v 2 /tmp/smartlab_door_%02d.jpg
```

## Audio

Detected sound card:

```text
Card: rockchip-es8390
Capture: hw:0,0
Playback: hw:0,0
Pulse sink: alsa_output.0.stereo-fallback
Pulse source: alsa_input.0.multichannel-input
```

The previous audio init script targeted a Bluetooth speaker and Logitech C930e microphone. Current hardware uses the RK1126B board ES8390 codec.

On 2026-06-02 a wired speaker was plugged into the audio jack. The codec reports:

```text
Headphone Jack: on
Headset Mic Jack: off
```

The audio init script now detects `Headphone Jack` (`amixer -c 0 cget numid=53`) and uses the wired speaker/headphone output when present. If the jack is not present, it falls back to the board speaker output.

Remote files changed on the RK1126B:

```text
/opt/smartlab-voice/audio-init.sh
/opt/smartlab-voice/audio-init.sh.bak-20260602-132417
/opt/smartlab-voice/audio-init.sh.bak-wired-20260602-135643
```

Final ES8390 mixer intent:

```text
When wired speaker is plugged in:
  Speaker: off
  spk switch: off
  Headphone: on
  hp switch: on

When wired speaker is not plugged in:
  Speaker: on
  spk switch: on
  Headphone: off
  hp switch: off

DACL: 191
DACR: 191
ADC MUX: AMIC
Main Mic: on
Headset Mic: off
ADCL PGA: 14
ADCR PGA: 14
ADCL: 245
ADCR: 245
ALC Capture Max Gain: 13
ALC Capture Target Level: 9
ALC: ADCL & ADCL ALC ON
```

Verification completed:

```text
aplay test tone: success
arecord 5 seconds: success
play recorded audio: success
speaker-to-mic acoustic loopback: success
final 3s record RMS: about -26.5 dB
final 3s record peak: about -10.7 dB
wired speaker/headphone output: detected and playback command succeeds
wired speaker normal-volume acoustic loopback RMS: about -27.0 dB
```

Useful manual test commands:

```bash
/etc/init.d/S42smartlab-audio restart

arecord -D hw:0,0 -f S16_LE -r 48000 -c 2 -d 3 /tmp/smartlab_mic_test.wav
aplay -D hw:0,0 /tmp/smartlab_mic_test.wav

ffmpeg -hide_banner -nostats -i /tmp/smartlab_mic_test.wav \
  -af astats=metadata=1:reset=0 -f null -
```

## Notes for Future Work

- Use `192.168.50.50` as the RK1126B primary address. Do not depend on the old direct Ethernet IPv6 link-local path.
- Use the by-id camera path when possible; `/dev/video52` is correct now but can change if USB enumeration changes.
- Any ROS2 camera node or vision service should apply `hflip,vflip` or call `/opt/smartlab-vision/capture-door-frame.sh`.
- Port `5000` is not currently listening on the RK1126B; SSH and nginx port `80` were reachable over Wi-Fi.
- The local reference captures from this session are also present under `C:\tmp` on the Windows workstation, but the repository image above is the one future threads should rely on.
