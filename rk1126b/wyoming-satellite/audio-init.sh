#!/bin/sh
set -u

SMARTLAB_AUDIO_ENV="${SMARTLAB_AUDIO_ENV:-/etc/smartlab/audio.env}"
if [ -f "$SMARTLAB_AUDIO_ENV" ]; then
  . "$SMARTLAB_AUDIO_ENV"
fi

BT_MAC="${BT_MAC:-5A:50:05:95:B5:A5}"
BT_OBJ="/org/bluez/hci0/dev_$(echo "$BT_MAC" | sed 's/:/_/g')"
BT_SINK="bluez_sink.$(echo "$BT_MAC" | sed 's/:/_/g').a2dp_sink"
MIC_SOURCE="${MIC_SOURCE:-alsa_input.usb-046d_Logitech_Webcam_C930e_596B5C9E-02.analog-stereo}"
SINK_VOLUME="${SINK_VOLUME:-130%}"
MIC_VOLUME="${MIC_VOLUME:-110%}"
C930E_CAPTURE="${C930E_CAPTURE:-54}"

hciconfig hci0 up 2>/dev/null || true
bluetoothctl power on >/dev/null 2>&1 || true
bluetoothctl trust "$BT_MAC" >/dev/null 2>&1 || true

# bluetoothctl connect returns UnknownMethod on the current Buildroot image.
# Calling the Audio Sink profile directly reconnects LF02 reliably.
dbus-send --system --print-reply --dest=org.bluez "$BT_OBJ" \
  org.bluez.Device1.ConnectProfile string:0000110b-0000-1000-8000-00805f9b34fb \
  >/tmp/smartlab-audio-connect.log 2>&1 || true

sleep 3
pactl set-default-sink "$BT_SINK" 2>/dev/null || true
pactl set-default-source "$MIC_SOURCE" 2>/dev/null || true
pactl set-sink-volume "$BT_SINK" "$SINK_VOLUME" 2>/dev/null || true
pactl set-source-volume "$MIC_SOURCE" "$MIC_VOLUME" 2>/dev/null || true
amixer -c 1 sset Mic "$C930E_CAPTURE" >/tmp/smartlab-c930e-mic.log 2>&1 || true
pactl info | grep -E 'Default Sink|Default Source' || true
pactl list sinks | sed -n "/$BT_SINK/,/Base Volume/p" | sed -n '/Name:/p;/Volume:/p;/Mute:/p' || true
pactl list sources | sed -n "/$MIC_SOURCE/,/Base Volume/p" | sed -n '/Name:/p;/Volume:/p;/Mute:/p' || true
bluetoothctl info "$BT_MAC" | grep -E 'Name:|Paired:|Trusted:|Connected:' || true
