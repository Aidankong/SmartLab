# RK1126B Bluetooth Audio

Current tested setup:

- Speaker: `LF02`
- Bluetooth MAC: `5A:50:05:95:B5:A5`
- PulseAudio sink: `bluez_sink.5A_50_05_95_B5_A5.a2dp_sink`
- Microphone: Logitech C930e
- PulseAudio source: `alsa_input.usb-046d_Logitech_Webcam_C930e_596B5C9E-02.analog-stereo`

## Pair And Connect

```sh
bluetoothctl
power on
agent on
default-agent
scan on
pair 5A:50:05:95:B5:A5
trust 5A:50:05:95:B5:A5
quit
```

On the current Buildroot image, `bluetoothctl connect` can return
`UnknownMethod`. Use the helper instead:

```sh
/opt/smartlab-voice/audio-init.sh
```

The helper calls BlueZ `ConnectProfile` for the Audio Sink profile and then sets
PulseAudio defaults. It also defaults LF02 to `130%`, the C930e PulseAudio
source to `110%`, and the C930e ALSA capture gain to `54`.

## Test Playback

```sh
sox -n -r 48000 -c 2 -b 16 /tmp/lf02-test.wav synth 1.2 sine 880 vol 0.45
paplay --device=bluez_sink.5A_50_05_95_B5_A5.a2dp_sink /tmp/lf02-test.wav
```

For closed-loop verification, record while playing a tone and check for a 1 kHz
peak in the C930e recording.

## Test Microphone

```sh
arecord -D plughw:1,0 -f S16_LE -r 16000 -c 1 -d 3 /tmp/c930e-mic.wav
sox /tmp/c930e-mic.wav -n stat
paplay --device=bluez_sink.5A_50_05_95_B5_A5.a2dp_sink /tmp/c930e-mic.wav
```

## Install Boot Helper

```sh
cp /opt/smartlab-voice/S42smartlab-audio /etc/init.d/S42smartlab-audio
chmod 755 /etc/init.d/S42smartlab-audio
```
