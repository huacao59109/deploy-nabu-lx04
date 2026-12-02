"""Acquire the pinned LX04 MeshGateway 0039 APK. Runs on the host, without ADB."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import zlib


APK_NAME = "MeshGateway-0039.apk"
APK_SIZE = 4_854_153
APK_SHA256 = "3b0a750e7287eccd40b9c69e24e1e76849d9ee19327117c5f00f872010512007"
SOURCE_API = "https://xiaoai.qgmzmy.me/api/fs/get"
SOURCE_PATH = "/lx04/rom/官改/Image sp6.zip"
ZIP_SIZE = 712_110_848
# This byte-aligned raw DEFLATE block in the pinned ZIP's system.img member
# can be decoded from an empty dictionary. The APK is contiguous in ext4.
RANGE_START = 12_487_500 + 387_984_514
RANGE_SIZE = 3_800_213
RANGE_SHA256 = "77957cd0fa726c069ca03d44bffe6fc93727ab9c584222838a13afc016fe0b2e"
EXPANDED_SIZE = 5_014_461
APK_OFFSET = 827_183_104 - 827_041_897
CACHE = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "Nabu-LX04" / "downloads"


def exact_apk(blob):
    if len(blob) != APK_SIZE or hashlib.sha256(blob).hexdigest() != APK_SHA256:
        raise ValueError("0039 APK 的大小或 SHA-256 不匹配。")
    return blob


def extract_apk(part):
    if len(part) != RANGE_SIZE or hashlib.sha256(part).hexdigest() != RANGE_SHA256:
        raise ValueError("SP6 压缩片段的大小或 SHA-256 不匹配。")
    inflater = zlib.decompressobj(-zlib.MAX_WBITS)
    image_part = inflater.decompress(part, EXPANDED_SIZE + 1)
    if len(image_part) != EXPANDED_SIZE or inflater.unconsumed_tail:
        raise ValueError("SP6 压缩片段展开长度异常。")
    return exact_apk(image_part[APK_OFFSET:APK_OFFSET + APK_SIZE])


def fetch_range():
    headers = {"User-Agent": "Mozilla/5.0 (Nabu LX04 deployment)", "Accept-Encoding": "identity"}
    metadata = Request(SOURCE_API, data=json.dumps({"path": SOURCE_PATH}).encode(),
                       headers={**headers, "Content-Type": "application/json"})
    with urlopen(metadata, timeout=25) as response:
        if urlsplit(response.geturl()).scheme != "https":
            raise ValueError("资源目录未使用 HTTPS。")
        raw = response.read(96 * 1024 + 1)
    if len(raw) > 96 * 1024:
        raise ValueError("资源目录响应过大。")
    info = json.loads(raw)
    if not isinstance(info, dict) or info.get("code") != 200:
        raise ValueError("镜像资源目录暂不可用。")
    entry = info.get("data")
    if not isinstance(entry, dict) or entry.get("size") != ZIP_SIZE:
        raise ValueError("镜像目录中的 SP6 版本或大小已变化。")
    url = entry.get("raw_url")
    if not isinstance(url, str) or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise ValueError("SP6 资源缺少 HTTPS 下载地址。")
    end = RANGE_START + RANGE_SIZE - 1
    request = Request(url, headers={**headers, "Range": f"bytes={RANGE_START}-{end}"})
    with urlopen(request, timeout=60) as response:
        if (urlsplit(response.geturl()).scheme != "https" or response.status != 206
                or response.headers.get("Content-Range") != f"bytes {RANGE_START}-{end}/{ZIP_SIZE}"):
            raise ValueError("镜像未返回指定的 HTTPS 字节范围，已停止下载。")
        return response.read(RANGE_SIZE + 1)


def read_apk(path):
    with path.open("rb") as stream:
        return exact_apk(stream.read(APK_SIZE + 1))


def acquire(args):
    target = (args.cache / APK_NAME).resolve()
    if args.apk is not None:
        blob = read_apk(args.apk)
    elif args.rom is not None:
        if args.rom.stat().st_size != ZIP_SIZE:
            raise ValueError("--rom 需要原始的 Image sp6.zip。")
        with args.rom.open("rb") as stream:
            stream.seek(RANGE_START)
            blob = extract_apk(stream.read(RANGE_SIZE))
    else:
        if target.exists():
            try:
                read_apk(target)
                return target
            except ValueError:
                if args.offline:
                    raise
                print("缓存校验失败，正在重新取得已锁定版本。", file=sys.stderr)
        if args.offline:
            raise ValueError("离线缓存缺少已校验的 0039 APK，请用 --apk 或 --rom 导入。")
        print("正在从公开 SP6 镜像获取 3,800,213 字节的网关组件片段。", file=sys.stderr)
        blob = extract_apk(fetch_range())

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as stream:
        partial = Path(stream.name)
    try:
        partial.write_bytes(blob)
        read_apk(partial)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE, help="verified APK cache directory")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--apk", type=Path, help="import an existing 0039 APK")
    source.add_argument("--rom", type=Path, help="read an existing original Image sp6.zip")
    source.add_argument("--offline", action="store_true", help="verify and use the existing cache only")
    args = parser.parse_args()
    try:
        print(acquire(args))
    except (HTTPError, URLError) as error:
        # The mirror's temporary URL may contain a signed query string.
        hint = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error.reason).__name__
        print(f"获取网关组件失败（{hint}）。可重试或用 --apk / --rom 离线导入。", file=sys.stderr)
        return 1
    except (OSError, ValueError, zlib.error) as error:
        print(f"获取网关组件失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
