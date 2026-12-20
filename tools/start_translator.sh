#!/bin/bash
# Start voice and image translation with one local Hy-MT instance.
set -euo pipefail
cd "$(dirname "$0")/.."
SCRIPT_PATH="$PWD/tools/start_translator.sh"

BIND="${TRANSLATOR_BIND:-}"
VOICE_PORT=8766
IMAGE_PORT=8767
APK_PORT=8768
WHISPER_PORT="${TRANSLATOR_WHISPER_PORT:-18765}"
ACTION=start
FOREGROUND=0
WORKER=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    start|--start) ACTION=start; shift ;;
    restart|--restart) ACTION=restart; shift ;;
    stop|--stop) ACTION=stop; shift ;;
    status|--status) ACTION=status; shift ;;
    --foreground) FOREGROUND=1; shift ;;
    --worker) WORKER=1; shift ;;
    --bind) BIND="${2:?missing --bind value}"; shift 2 ;;
    --voice-port) VOICE_PORT="${2:?missing --voice-port value}"; shift 2 ;;
    --image-port) IMAGE_PORT="${2:?missing --image-port value}"; shift 2 ;;
    --apk-port) APK_PORT="${2:?missing --apk-port value}"; shift 2 ;;
    --help|-h)
      echo "Usage: tools/start_translator.sh [start|restart|stop|status] [--foreground] [--bind IPv4] [--voice-port PORT] [--image-port PORT] [--apk-port PORT]"
      echo "Default bind: 10.10.10.1 for the phone. Use --bind 127.0.0.1 only for local testing."
      echo "Start and restart return to the terminal after Whisper, voice, image, and APK services are healthy."
      exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done
STATE_DIR="$PWD/.state"
PID_FILE="$STATE_DIR/translator-services.pid"
LOG_DIR="${TRANSLATOR_LOG_DIR:-${TMPDIR:-/tmp}/translator-services}"
START_LOG="$LOG_DIR/startup.log"
SERVICE_LABEL=local.translator.mvp.services
launch_job_pid() {
  launchctl list | /usr/bin/awk -v label="$SERVICE_LABEL" '$3 == label {print $1; found=1; exit} END {if (!found) exit 1}'
}
managed_pid() {
  [[ -f "$PID_FILE" ]] || return 1
  local pid command
  IFS= read -r pid < "$PID_FILE" || return 1
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  command="$(ps -p "$pid" -o command= 2>/dev/null)" || return 1
  [[ "$command" == *"tools/start_translator.sh"* ]] || return 1
  printf '%s\n' "$pid"
}
stop_managed() {
  local pid
  if ! pid="$(managed_pid)"; then
    if launch_job_pid >/dev/null 2>&1; then
      launchctl remove "$SERVICE_LABEL"
      echo "Removed inactive translator job."
    else
      echo "No managed translator process is running."
    fi
    return 0
  fi
  echo "Stopping translator process $pid..."
  if launch_job_pid >/dev/null 2>&1; then
    launchctl remove "$SERVICE_LABEL"
  else
    kill -TERM "$pid"
  fi
  for ((attempt=0; attempt<100; attempt++)); do
    if ! managed_pid >/dev/null; then echo "Translator stopped."; return 0; fi
    sleep 0.1
  done
  echo "Translator process $pid did not stop; see $START_LOG" >&2
  return 1
}
if [[ "$ACTION" == status ]]; then
  if pid="$(managed_pid)"; then
    echo "Translator running (PID $pid):"
    sed -n '2,$p' "$PID_FILE"
    active_bind="$(sed -n 's/^bind=//p' "$PID_FILE")"
    active_voice="$(sed -n 's/^voice=//p' "$PID_FILE")"
    active_image="$(sed -n 's/^image=//p' "$PID_FILE")"
    active_apk="$(sed -n 's/^apk=//p' "$PID_FILE")"
    active_whisper="$(sed -n 's/^whisper=//p' "$PID_FILE")"
    for entry in "Whisper|http://[::1]:$active_whisper/health" \
                 "Voice|http://$active_bind:$active_voice/health" \
                 "Image|http://$active_bind:$active_image/health" \
                 "APK|http://$active_bind:$active_apk/health"; do
      name="${entry%%|*}"; url="${entry#*|}"
      if curl --noproxy '*' -g -fsS --max-time 2 "$url" >/dev/null 2>&1; then
        echo "$name: healthy at $url"
      else
        echo "$name: unavailable at $url"
      fi
    done
  else
    echo "No managed translator process is running."
  fi
  exit 0
fi
if [[ "$ACTION" == stop ]]; then stop_managed; exit 0; fi
if [[ "$ACTION" == restart ]]; then stop_managed; fi
if pid="$(managed_pid)"; then
  echo "Translator is already running (PID $pid). Use --restart to replace it or --status to inspect it." >&2
  exit 2
fi
if [[ "$VOICE_PORT" == "$IMAGE_PORT" || "$VOICE_PORT" == "$APK_PORT" || "$VOICE_PORT" == "$WHISPER_PORT" ||
      "$IMAGE_PORT" == "$APK_PORT" || "$IMAGE_PORT" == "$WHISPER_PORT" || "$APK_PORT" == "$WHISPER_PORT" ||
      ! "$VOICE_PORT" =~ ^[0-9]+$ || ! "$IMAGE_PORT" =~ ^[0-9]+$ ||
      ! "$APK_PORT" =~ ^[0-9]+$ || ! "$WHISPER_PORT" =~ ^[0-9]+$ ]] ||
   (( VOICE_PORT < 1 || VOICE_PORT > 65535 || IMAGE_PORT < 1 || IMAGE_PORT > 65535 ||
      APK_PORT < 1 || APK_PORT > 65535 || WHISPER_PORT < 1 || WHISPER_PORT > 65535 )); then
  echo "Voice, image, APK, and Whisper ports must be distinct numbers from 1 to 65535." >&2; exit 2
fi
PYTHON="$PWD/.venv-hymt/bin/python"
WHISPER="$PWD/references/whisper.cpp/build/bin/whisper-server"
WHISPER_MODEL="$PWD/models/ggml-large-v3-turbo-q5_0.bin"
HYMT_MODEL_PATH="${HYMT_MODEL_PATH:-$PWD/models/Hy-MT2-7B-4bit}"
APK_PATH="$PWD/android/app/build/outputs/apk/debug/app-debug.apk"
for path in "$PYTHON" "$WHISPER" "$WHISPER_MODEL" "$HYMT_MODEL_PATH/model.safetensors"; do
  if [[ ! -e "$path" ]]; then echo "Missing required runtime file: $path" >&2; exit 2; fi
done
if [[ ! -s "$APK_PATH" ]]; then
  echo "APK is missing: $APK_PATH. Build it with 'cd android && ./gradlew :app:assembleDebug --offline'." >&2
  exit 2
fi
for port in "$WHISPER_PORT" "$VOICE_PORT" "$IMAGE_PORT" "$APK_PORT"; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is already in use. Stop the existing translator before starting another." >&2
    exit 2
  fi
done

source_ready() {
  /sbin/ifconfig bond0 2>/dev/null | /usr/bin/awk '$1=="inet" && $2=="10.10.10.1" {found=1} END {exit !found}'
}
if [[ -z "$BIND" ]]; then BIND=10.10.10.1; fi
if [[ "$BIND" == 10.10.10.1 ]] && ! source_ready; then
  if [[ ! -f .state/feth-bond-source.state ]]; then
    echo "10.10.10.1 is unavailable; set up the local source with tools/stage1_feth_bond_source.sh first." >&2
    exit 2
  fi
  echo "Restoring the offline 10.10.10.1 source (macOS may request administrator authentication)..."
  bash tools/stage1_feth_bond_source.sh restore --apply
  source_ready || { echo "The 10.10.10.1 source is still unavailable." >&2; exit 1; }
fi
if (( WORKER == 0 && FOREGROUND == 0 )); then
  mkdir -p "$LOG_DIR"
  chmod 700 "$LOG_DIR"
  LAUNCH_LOG="$LOG_DIR/launch.log"
  LAUNCH_ERROR_LOG="$LOG_DIR/launch-error.log"
  : > "$LAUNCH_LOG"
  : > "$LAUNCH_ERROR_LOG"
  if launch_job_pid >/dev/null 2>&1; then launchctl remove "$SERVICE_LABEL"; fi
  launchctl submit -l "$SERVICE_LABEL" -o "$LAUNCH_LOG" -e "$LAUNCH_ERROR_LOG" -- \
    /usr/bin/env TRANSLATOR_BIND="$BIND" TRANSLATOR_WHISPER_PORT="$WHISPER_PORT" \
    /bin/bash "$SCRIPT_PATH" --worker --voice-port "$VOICE_PORT" --image-port "$IMAGE_PORT" --apk-port "$APK_PORT"
  printed_lines=0
  for ((attempt=0; attempt<150; attempt++)); do
    current_lines="$(wc -l < "$LAUNCH_LOG")"
    if (( current_lines > printed_lines )); then
      sed -n "$((printed_lines + 1)),${current_lines}p" "$LAUNCH_LOG"
      printed_lines="$current_lines"
    fi
    job_pid="$(launch_job_pid 2>/dev/null || true)"
    if [[ -z "$job_pid" || "$job_pid" == '-' ]]; then
      cat "$LAUNCH_ERROR_LOG" >&2
      echo "Translator startup failed; see $LAUNCH_LOG and $LAUNCH_ERROR_LOG" >&2
      launchctl remove "$SERVICE_LABEL" 2>/dev/null || true
      exit 1
    fi
    if pid="$(managed_pid)" && [[ "$pid" == "$job_pid" ]] &&
       curl --noproxy '*' -g -fsS --max-time 2 "http://[::1]:$WHISPER_PORT/health" >/dev/null 2>&1 &&
       curl --noproxy '*' -g -fsS --max-time 2 "http://$BIND:$VOICE_PORT/health" >/dev/null 2>&1 &&
       curl --noproxy '*' -g -fsS --max-time 2 "http://$BIND:$IMAGE_PORT/health" >/dev/null 2>&1 &&
       curl --noproxy '*' -g -fsS --max-time 2 "http://$BIND:$APK_PORT/health" >/dev/null 2>&1; then
      echo "Translator is running in the background (PID $pid): voice=$BIND:$VOICE_PORT, image=$BIND:$IMAGE_PORT, APK=http://$BIND:$APK_PORT/translator.apk, Whisper=[::1]:$WHISPER_PORT."
      echo "Use --status, --restart, or --stop."
      exit 0
    fi
    sleep 1
  done
  launchctl remove "$SERVICE_LABEL" 2>/dev/null || true
  echo "Translator startup timed out; see $LAUNCH_LOG" >&2
  exit 1
fi
mkdir -p "$LOG_DIR"
chmod 700 "$LOG_DIR"
mkdir -p "$STATE_DIR"
if [[ -f "$PID_FILE" ]]; then rm "$PID_FILE"; fi
printf '%s\nbind=%s\nvoice=%s\nimage=%s\napk=%s\nwhisper=%s\n' "$$" "$BIND" "$VOICE_PORT" "$IMAGE_PORT" "$APK_PORT" "$WHISPER_PORT" > "$PID_FILE"
chmod 600 "$PID_FILE"
: > "$START_LOG"
log() {
  printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$*" | tee -a "$START_LOG"
}
WHISPER_LOG="$LOG_DIR/whisper.log"
VOICE_LOG="$LOG_DIR/voice.log"
IMAGE_LOG="$LOG_DIR/image.log"
APK_LOG="$LOG_DIR/apk.log"
WHISPER_PID= VOICE_PID= IMAGE_PID= APK_PID=
cleanup() {
  trap - EXIT INT TERM
  log "Stopping translator services..."
  for pid in "$APK_PID" "$IMAGE_PID" "$VOICE_PID" "$WHISPER_PID"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi
  done
  for pid in "$APK_PID" "$IMAGE_PID" "$VOICE_PID" "$WHISPER_PID"; do
    if [[ -n "$pid" ]]; then wait "$pid" 2>/dev/null || true; fi
  done
  local owner
  if IFS= read -r owner < "$PID_FILE" 2>/dev/null && [[ "$owner" == "$$" ]]; then rm "$PID_FILE"; fi
  log "Translator stopped."
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
ready() {
  local pid="$1" url="$2" log="$3" limit="$4"
  for ((i=0; i<limit; i++)); do
    if curl --noproxy '*' -g -fsS --max-time 2 "$url" >/dev/null 2>&1; then return 0; fi
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "Service exited before $url became healthy. Recent log:" >&2
      tail -n 40 "$log" >&2
      return 1
    fi
    sleep 1
  done
  echo "Timed out waiting for $url. Recent log:" >&2
  tail -n 40 "$log" >&2
  return 1
}

log "Starting translator (PID $$), bind=$BIND; logs=$LOG_DIR"
log "Starting Whisper on [::1]:$WHISPER_PORT using $(basename "$WHISPER_MODEL")"
"$WHISPER" --model "$WHISPER_MODEL" --host ::1 --port "$WHISPER_PORT" --language auto --no-fallback >"$WHISPER_LOG" 2>&1 &
WHISPER_PID=$!
ready "$WHISPER_PID" "http://[::1]:$WHISPER_PORT/health" "$WHISPER_LOG" 120
log "Whisper ready: http://[::1]:$WHISPER_PORT/health (log: $WHISPER_LOG)"
log "Loading Hy-MT on $BIND:$VOICE_PORT using $(basename "$HYMT_MODEL_PATH")"
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TRANSLATION_BACKEND=hymt HYMT_MODEL_PATH="$HYMT_MODEL_PATH" \
  WHISPER_INFERENCE_URL="http://[::1]:$WHISPER_PORT/inference" \
  "$PYTHON" tools/stage4_server.py --bind "$BIND" --port "$VOICE_PORT" >"$VOICE_LOG" 2>&1 &
VOICE_PID=$!
ready "$VOICE_PID" "http://$BIND:$VOICE_PORT/health" "$VOICE_LOG" 120
log "Voice ready: http://$BIND:$VOICE_PORT/health (log: $VOICE_LOG)"
log "Starting image translation on $BIND:$IMAGE_PORT; forwarding to the same Hy-MT instance"
"$PYTHON" tools/image_port_proxy.py --bind "$BIND" --port "$IMAGE_PORT" --upstream-host "$BIND" --upstream-port "$VOICE_PORT" >"$IMAGE_LOG" 2>&1 &
IMAGE_PID=$!
ready "$IMAGE_PID" "http://$BIND:$IMAGE_PORT/health" "$IMAGE_LOG" 15
log "Image ready: http://$BIND:$IMAGE_PORT/health (log: $IMAGE_LOG)"
log "Starting APK download on $BIND:$APK_PORT using $(basename "$APK_PATH") ($(stat -f '%z bytes' "$APK_PATH"))"
"$PYTHON" tools/apk_download_server.py --bind "$BIND" --port "$APK_PORT" --apk "$APK_PATH" >"$APK_LOG" 2>&1 &
APK_PID=$!
ready "$APK_PID" "http://$BIND:$APK_PORT/health" "$APK_LOG" 15
log "APK ready: http://$BIND:$APK_PORT/translator.apk (log: $APK_LOG)"

log "Translator ready: voice=http://$BIND:$VOICE_PORT, image=http://$BIND:$IMAGE_PORT, APK=http://$BIND:$APK_PORT/translator.apk, Whisper=[::1]:$WHISPER_PORT"
if [[ "$BIND" == 10.10.10.1 ]]; then
  if [[ "$(/usr/libexec/PlistBuddy -c 'Print :NAT:Enabled' /Library/Preferences/SystemConfiguration/com.apple.nat.plist 2>/dev/null)" == 1 ]]; then
    log "macOS Internet Sharing is configured on; verify the phone can see the Wi-Fi hotspot."
  else
    log "macOS Internet Sharing is OFF. Enable it in System Settings before using the phone."
  fi
else
  log "Local-only bind: the phone cannot reach 127.0.0.1."
fi
if (( FOREGROUND == 1 )); then
  log "Foreground mode: press Ctrl-C to stop."
else
  log "Background mode: use './tools/start_translator.sh --status|--restart|--stop'."
fi
while :; do
  for pid in "$WHISPER_PID" "$VOICE_PID" "$IMAGE_PID" "$APK_PID"; do
    if ! kill -0 "$pid" 2>/dev/null; then
      log "A translator process stopped unexpectedly; inspect $LOG_DIR" >&2
      exit 1
    fi
  done
  sleep 2
done
