"""Check or repair the verified SP5.5 MeshGateway and MicoLauncher combination."""

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


GATEWAY = "com.xiaomi.mesh.gateway"
LAUNCHER = "com.xiaomi.micolauncher"
STOCK_GATEWAY_PATH = "/system/app/MeshGateway/MeshGateway.apk"
LAUNCHER_SHA256 = "159385ad7b500ac51c436574b1de19fb16bba2ae6599d9cd5abbcaed0fc508c6"
GATEWAY_0038_SHA256 = "6644b5b1a7949aaca34998f5689a790208d29e9b2790c380d141000e75cc57e6"
GATEWAY_0039_SHA256 = "3b0a750e7287eccd40b9c69e24e1e76849d9ee19327117c5f00f872010512007"


def adb_run(executable, *args, timeout=60):
    proc = subprocess.run([executable, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    if proc.returncode:
        raise RuntimeError((proc.stderr.strip() or proc.stdout.strip() or "ADB command failed")[:350])
    return proc.stdout.strip()


def select_device(executable, serial):
    output = adb_run(executable, "devices")
    lines = output.splitlines()
    if not lines or lines[0].strip() != "List of devices attached":
        raise ValueError("Unrecognized adb devices response")
    devices = {}
    for line in lines[1:]:
        if line.strip():
            name, state = line.split(None, 1)
            devices[name] = state.strip()
    if serial is None:
        if len(devices) != 1:
            raise ValueError("Select the LX04 using --serial from adb devices")
        serial = next(iter(devices))
    if devices.get(serial) != "device":
        raise ValueError("Selected device is missing, offline or not authorized")
    return serial


def enabled_package(shell, package):
    output = shell("pm", "list", "packages", "-e", "--user", "0", package)
    lines = output.splitlines()
    if any(not line.startswith("package:") for line in lines):
        raise RuntimeError("Cannot read enabled packages for user 0")
    return "package:" + package in lines


def active_apk(shell, package):
    # pm path returns the active APK, while dumpsys can also list a hidden system version.
    raw = shell("pm", "path", "--user", "0", package)
    match = re.fullmatch(r"package:(/[a-zA-Z0-9_./=+~-]+\.apk)", raw)
    if not match:
        raise ValueError("Cannot identify a single active APK for " + package)
    return match[1]


def device_hash(shell, path):
    output = shell("sha256sum", path)
    match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?" + re.escape(path), output)
    if not match:
        raise ValueError("Cannot verify APK SHA-256 on the selected device")
    return match[1].lower()


def inspect(shell):
    expected = {"ro.product.device": "mi_lx04", "ro.product.model": "LX04",
                "ro.build.version.sdk": "27", "sys.boot_completed": "1"}
    for prop, value in expected.items():
        if shell("getprop", prop) != value:
            return "NOT_APPLICABLE", "Unexpected " + prop + "; check the target and its boot state."
    for package in (LAUNCHER, GATEWAY):
        if not enabled_package(shell, package):
            return "NOT_APPLICABLE", package + " is absent or disabled for user 0."
    if device_hash(shell, active_apk(shell, LAUNCHER)) != LAUNCHER_SHA256:
        return "NOT_APPLICABLE", "The active launcher differs from the verified SP5.5 launcher."
    path = active_apk(shell, GATEWAY)
    digest = device_hash(shell, path)
    if digest == GATEWAY_0039_SHA256:
        return "ALREADY_FIXED", "The verified 0039 gateway APK is already active."
    if path == STOCK_GATEWAY_PATH and digest == GATEWAY_0038_SHA256:
        return "REPAIR_AVAILABLE", "Verified SP5.5 stock 0038 gateway and matching launcher."
    return "NOT_APPLICABLE", "The active gateway is a different build or an existing user update."


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="check", choices=("check", "apply"))
    parser.add_argument("--serial", help="ADB serial; optional with exactly one connected device")
    parser.add_argument("--adb", default="adb", help="Path to the Android platform-tools adb executable")
    parser.add_argument("--apk", type=Path, help="Original verified MeshGateway 0039 APK for apply")
    args = parser.parse_args(argv)
    serial = select_device(args.adb, args.serial)

    def shell(*words):
        return adb_run(args.adb, "-s", serial, "shell", *words)

    status, message = inspect(shell)
    print(f"{status}: {message}")
    if status == "NOT_APPLICABLE":
        return 2 if args.command == "apply" else 0
    if args.command == "check" or status == "ALREADY_FIXED":
        return 0
    if not args.apk:
        raise ValueError("Supply --apk with the verified MeshGateway 0039 APK")
    with tempfile.TemporaryDirectory() as temp:
        # Keep the exact verified bytes for install even if a download cache changes.
        staged = Path(temp) / "MeshGateway.apk"
        shutil.copyfile(args.apk, staged)
        if hashlib.sha256(staged.read_bytes()).hexdigest() != GATEWAY_0039_SHA256:
            raise ValueError("Unexpected SHA-256 for the 0039 gateway APK")
        response = adb_run(args.adb, "-s", serial, "install", "-r", str(staged), timeout=180)
        if "Success" not in response.splitlines():
            raise RuntimeError("Android did not confirm the package update: " + response[:350])
    if inspect(shell)[0] != "ALREADY_FIXED":
        raise RuntimeError("After installation the active gateway could not be verified as 0039")
    print("UPDATED: Active 0039 gateway APK verified. Test the Mesh switch in the XiaoAI speaker app.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit("Mesh gateway check failed: " + str(error))
