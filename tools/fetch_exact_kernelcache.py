#!/usr/bin/env python3
"""Fetch the exact 24A5390f iPhone12,3 kernelcache from Apple's IPSW.

Uses HTTP Range reads so the full 10.9 GB IPSW is never downloaded. The
BuildManifest is checked to ensure the kernelcache.release.iphone12 member
belongs to the d421ap (iPhone12,3 / iPhone12,5) restore identity, then the
IM4P is verified by size and SHA-256 before it is written for packaging.
"""

import hashlib
import io
import os
import plistlib
import struct
import sys
import time
import urllib.request
import zipfile
import zlib

IPSW_URL = (
    "https://updates.cdn-apple.com/2026SpringSeed/fullrestores/140-57661/"
    "BD30263B-F01D-4009-A05A-2DB9AD23AC0F/"
    "iPhone12,3,iPhone12,5_27.0_24A5390f_Restore.ipsw"
)
DEFAULT_OUTPUT = os.path.join(
    "kernelcache-24A5390f", "kernelcache.iPhone12,3-24A5390f.im4p")
EXPECTED_SIZE = 22017017
EXPECTED_SHA256 = (
    "8a4a15b0eb8ffe678b0921f8fb7494b7a42261af6e18e66348dffa7db3f0801b")
TARGET_BOARD = "d421ap"


class HTTPRangeFile(io.RawIOBase):
    def __init__(self, url):
        self.url = url
        self.pos = 0
        self.opener = urllib.request.build_opener()
        self.size = self._get_size()

    def _request(self, start, end):
        req = urllib.request.Request(
            self.url,
            headers={
                "Range": "bytes=%d-%d" % (start, end),
                "Accept-Encoding": "identity",
                "User-Agent": "terminus-kernelcache-fetch/1.0",
            },
        )
        last_error = None
        for attempt in range(5):
            try:
                with self.opener.open(req, timeout=180) as response:
                    if response.status != 206:
                        raise RuntimeError(
                            "expected HTTP 206, got %d" % response.status)
                    data = response.read()
                expected = end - start + 1
                if len(data) != expected:
                    raise RuntimeError(
                        "short range read: %d != %d" % (len(data), expected))
                return data
            except Exception as error:
                last_error = error
                if attempt < 4:
                    time.sleep(2 * (attempt + 1))
        raise last_error

    def _get_size(self):
        req = urllib.request.Request(
            self.url,
            headers={
                "Range": "bytes=0-0",
                "Accept-Encoding": "identity",
                "User-Agent": "terminus-kernelcache-fetch/1.0",
            },
        )
        with self.opener.open(req, timeout=180) as response:
            content_range = response.headers.get("Content-Range", "")
        if "/" not in content_range:
            raise RuntimeError("server did not provide Content-Range")
        return int(content_range.rsplit("/", 1)[1])

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        if whence == 0:
            new_pos = offset
        elif whence == 1:
            new_pos = self.pos + offset
        elif whence == 2:
            new_pos = self.size + offset
        else:
            raise ValueError("invalid whence")
        if new_pos < 0:
            raise ValueError("negative seek position")
        self.pos = new_pos
        return self.pos

    def read(self, size=-1):
        if size is None or size < 0:
            size = max(0, self.size - self.pos)
        if size == 0 or self.pos >= self.size:
            return b""
        end = min(self.size, self.pos + size) - 1
        data = self._request(self.pos, end)
        self.pos += len(data)
        return data

    def readinto(self, buffer):
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)


def extract_zip_entry(remote, archive, name):
    info = archive.getinfo(name)
    remote.seek(info.header_offset)
    header = remote.read(30)
    if len(header) != 30:
        raise RuntimeError("short local file header")
    fields = struct.unpack("<IHHHHHIIIHH", header)
    (signature, _version, _flags, method, _mtime, _mdate, crc,
     csize, usize, name_len, extra_len) = fields
    if signature != 0x04034B50:
        raise RuntimeError("bad local file header signature")
    remote.seek(info.header_offset + 30 + name_len + extra_len)
    compressed = remote.read(csize)
    if method == 0:
        data = compressed
    elif method == 8:
        data = zlib.decompress(compressed, -15)
    else:
        raise RuntimeError("unsupported compression method %d" % method)
    if len(data) != usize:
        raise RuntimeError(
            "decompressed size mismatch: %d != %d" % (len(data), usize))
    if (zlib.crc32(data) & 0xFFFFFFFF) != crc:
        raise RuntimeError("CRC mismatch for %s" % name)
    return data


def main():
    output = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUTPUT
    print("Opening remote IPSW:", IPSW_URL, flush=True)
    remote = HTTPRangeFile(IPSW_URL)
    print("IPSW size:", remote.size, flush=True)
    with zipfile.ZipFile(remote) as archive:
        manifest_bytes = extract_zip_entry(
            remote, archive, "BuildManifest.plist")
        manifest = plistlib.loads(manifest_bytes)
        kernel_entry = None
        for identity in manifest.get("BuildIdentities", []):
            info = identity.get("Info", {})
            if str(info.get("Variant", "")).startswith("Research"):
                continue
            if str(info.get("DeviceClass", "")).lower() == TARGET_BOARD:
                kernel_entry = (
                    identity["Manifest"]["KernelCache"]["Info"]["Path"])
                print("Matched BuildIdentity:", info.get("DeviceClass"),
                      info.get("Variant"), "KernelCache:", kernel_entry,
                      flush=True)
                break
        if kernel_entry != "kernelcache.release.iphone12":
            raise RuntimeError(
                "unexpected kernelcache entry for board %s: %r"
                % (TARGET_BOARD, kernel_entry))
        started = time.time()
        print("Downloading", kernel_entry, flush=True)
        data = extract_zip_entry(remote, archive, kernel_entry)
        print("Downloaded %d bytes in %.1f seconds"
              % (len(data), time.time() - started), flush=True)
    digest = hashlib.sha256(data).hexdigest()
    print("IM4P size:", len(data))
    print("IM4P SHA256:", digest)
    if len(data) != EXPECTED_SIZE or digest != EXPECTED_SHA256:
        raise RuntimeError("fetched kernelcache does not match the exact build")
    os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
    with open(output, "wb") as handle:
        handle.write(data)
    print("Wrote", output, flush=True)


if __name__ == "__main__":
    main()
