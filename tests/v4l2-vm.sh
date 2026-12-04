#!/usr/bin/env bash
# Fedora integration test. The guest uses a virtual USB gadget and synthetic MJPEG.
set -euo pipefail

if [[ ${1:-} != --guest ]]; then
    root=$(cd "$(dirname "$0")/.." && pwd)
    stage=$(mktemp -d)
    trap 'rm -rf -- "$stage"' EXIT
    chmod 755 "$stage"
    cp "$0" "$root/core/sony-rx100-camera-service" "$root/v4l2/sony-rx100-v4l2" \
        "$root/v4l2/70-sony-rx100-v4l2.rules" "$stage/"
    cp "${V4L2_RELAYD:-/usr/bin/v4l2-relayd}" "$stage/v4l2-relayd"
    vng --run "/usr/lib/modules/$(uname -r)/vmlinuz" --user root \
        --force-9p --memory 1G --cpus 2 --rodir="/mnt=$stage" --overlay-rwdir=/usr/bin \
        --exec 'bash /mnt/v4l2-vm.sh --guest'
    exit
fi

# Guard against running the fixture on the host. /usr/bin is a guest-only overlay.
[[ $(cat /proc/1/comm) == virtme-ng-init ]]
[[ $(findmnt -no FSTYPE -T /usr/bin) == overlay ]]
work=/run/sony-v4l2-test
install -d -m755 "$work" /run/sony-rx100-v4l2 /run/udev/rules.d
export XDG_RUNTIME_DIR="$work/session" XDG_STATE_HOME="$work/session/state"
export XDG_CONFIG_HOME="$work/session/config" XDG_CACHE_HOME="$work/session/cache"
install -d -m700 -o nobody -g nobody "$XDG_RUNTIME_DIR"
media=(setpriv --reuid=nobody --regid=nobody --groups=video)
install -m755 /mnt/v4l2-relayd /usr/bin/v4l2-relayd
install -m644 /mnt/70-sony-rx100-v4l2.rules /run/udev/rules.d/
udevadm control --reload
rm /usr/bin/gphoto2
cat >/usr/bin/gphoto2 <<'MOCK'
#!/bin/bash
echo $$ >> "$XDG_RUNTIME_DIR/captures"
exec gst-launch-1.0 -q videotestsrc is-live=true pattern=white ! \
   video/x-raw,width=1024,height=576,framerate=30/1 ! jpegenc ! fdsink fd=1
MOCK
chmod 755 /usr/bin/gphoto2

# The policy-only profile connects streams without opening unrelated video devices.
"${media[@]}" pipewire >"$work/pipewire.log" 2>&1 &
"${media[@]}" dbus-run-session -- wireplumber --profile=policy >"$work/policy.log" 2>&1 &
wait_for() {
    for ((attempt=0; attempt<100; attempt++)); do
        if "$@"; then return 0; fi
        sleep 0.1
    done
    return 1
}
trap 'code=$?; if [[ $code != 0 ]]; then tail -n40 "$work"/*.log >&2; fi; exit "$code"' EXIT
wait_for test -S "$XDG_RUNTIME_DIR/pipewire-0"
"${media[@]}" /mnt/sony-rx100-camera-service >"$work/core.log" 2>&1 &
/mnt/sony-rx100-v4l2 node >"$work/node.log" 2>&1 &
"${media[@]}" /mnt/sony-rx100-v4l2 relay >"$work/relay.log" 2>&1 &

mountpoint -q /sys/kernel/config || mount -t configfs configfs /sys/kernel/config
modprobe dummy_hcd
modprobe libcomposite
modprobe usb_f_acm
gadget=/sys/kernel/config/usb_gadget/camera
mkdir "$gadget"
echo 0x054c > "$gadget/idVendor"
echo 0x0cae > "$gadget/idProduct"
mkdir "$gadget/configs/c.1" "$gadget/functions/acm.usb0"
ln -s "$gadget/functions/acm.usb0" "$gadget/configs/c.1/"
udc=$(ls /sys/class/udc | head -1)
camera=/dev/sony-rx100-vii
for cycle in 1 2; do
    [[ ! -e $camera ]]
    echo "$udc" > "$gadget/UDC"
    wait_for test -c "$camera"
    printf 'USB connection %s created %s\n' "$cycle" "$(readlink -f "$camera")"
    # With exclusive_caps the capture capability appears once relayd is ready.
    ready() { v4l2-ctl -d "$camera" --get-fmt-video >/dev/null 2>&1; }
    wait_for ready
    count=0
    if [[ -f $XDG_RUNTIME_DIR/captures ]]; then count=$(wc -l < "$XDG_RUNTIME_DIR/captures"); fi
    [[ $count -eq $((cycle-1)) ]]
    timeout 18s "${media[@]}" /usr/bin/python3 - "$camera" <<'PY'
import subprocess
import sys
capture = subprocess.Popen(
    ["v4l2-ctl", "-d", sys.argv[1], "--stream-mmap=3", "--stream-to=-"],
    stdout=subprocess.PIPE,
)
try:
    seen = set()
    for _ in range(300):
        frame = capture.stdout.read(1024 * 576 * 2)
        assert len(frame) == 1024 * 576 * 2, "short frame"
        seen.add(frame[:4].hex())
        if min(frame[:32:2]) > 200 and all(125 <= v <= 131 for v in frame[1:32:2]):
            print("Received synthetic camera pixels from the kernel video device", flush=True)
            break
    else:
        raise AssertionError(f"no white MJPEG frames, observed YUY2 samples: {seen}")
finally:
    capture.terminate()
    capture.wait(timeout=3)
PY
    test "$(wc -l < "$XDG_RUNTIME_DIR/captures")" -eq "$cycle"
    pid=$(tail -n1 "$XDG_RUNTIME_DIR/captures")
    wait_for test ! -e "/proc/$pid"
    echo '' > "$gadget/UDC"
    wait_for test ! -e "$camera"
    printf 'USB disconnection %s removed the camera and stopped capture\n' "$cycle"
done
