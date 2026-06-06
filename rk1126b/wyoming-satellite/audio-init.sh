#!/bin/sh
# SmartLab board audio setup for RK1126B / ES8390.
# Uses wired speaker/headphone output when a jack is detected; otherwise falls back to board speaker.

set -u
LOG="/tmp/smartlab-audio-init.log"

log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"
}

run() {
  "$@" >> "$LOG" 2>&1 || log "command failed: $*"
}

: > "$LOG"
log "starting SmartLab board audio init"

# Prefer the board PulseAudio paths when Pulse is available.
if command -v pactl >/dev/null 2>&1; then
  run pactl set-default-sink alsa_output.0.stereo-fallback
  run pactl set-default-source alsa_input.0.multichannel-input
  run pactl set-sink-volume alsa_output.0.stereo-fallback 90%
  run pactl set-source-volume alsa_input.0.multichannel-input 120%
fi

HP_JACK="off"
if amixer -c 0 cget numid=53 2>/dev/null | grep -q 'values=on'; then
  HP_JACK="on"
fi
log "Headphone Jack: $HP_JACK"

# Playback routing. External wired speaker is detected as the Headphone Jack.
if [ "$HP_JACK" = "on" ]; then
  log "using wired speaker/headphone output"
  run amixer -c 0 sset 'Speaker' off
  run amixer -c 0 sset 'spk switch' off
  run amixer -c 0 sset 'Headphone' on
  run amixer -c 0 sset 'hp switch' on
else
  log "using board speaker output"
  run amixer -c 0 sset 'Headphone' off
  run amixer -c 0 sset 'hp switch' off
  run amixer -c 0 sset 'Speaker' on
  run amixer -c 0 sset 'spk switch' on
fi

run amixer -c 0 sset 'DACL' 191
run amixer -c 0 sset 'DACR' 191

# Hardware codec routing and practical voice-capture gain.
run amixer -c 0 sset 'ADC MUX' 'AMIC'
run amixer -c 0 sset 'Main Mic' on
run amixer -c 0 sset 'Headset Mic' off
run amixer -c 0 sset 'ADCL PGA' 14
run amixer -c 0 sset 'ADCR PGA' 14
run amixer -c 0 sset 'ADCL' 245
run amixer -c 0 sset 'ADCR' 245
run amixer -c 0 sset 'ALC Capture Max Gain' 13
run amixer -c 0 sset 'ALC Capture Target Level' 9
run amixer -c 0 sset 'ALC' 'ADCL & ADCL ALC ON'

# Store as an ALSA fallback if the image restores mixer state at boot.
run alsactl store 0

log "defaults:"
if command -v pactl >/dev/null 2>&1; then
  pactl info >> "$LOG" 2>&1 || true
fi
amixer -c 0 cget numid=53 >> "$LOG" 2>&1 || true
amixer -c 0 scontents >> "$LOG" 2>&1 || true
log "SmartLab board audio init done"
exit 0
