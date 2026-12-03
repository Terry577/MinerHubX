#!/usr/bin/env python3
"""Install only Oyster from a pinned, SHA-256 verified official Pearl release."""
import hashlib
import os
from pathlib import Path
import platform
import shutil
import sys
import tarfile
import tempfile
import urllib.request

VERSION = "v1.5.8"
# GitHub Release asset digests, pinned when MinerHubX 1.1.0 was authored.
DIGESTS = {
    "linux-amd64": "7c9de0aaafe609a094e0429e3937f7cebb561fdc729218a60fad41555e622a0e",
    "linux-arm64": "6b3de80ad6f7adbbfcea5394f2a90ad8cca9b839c0b92f7fc83f8686504be389",
    "darwin-amd64": "d7c2526fcfea5505d1dd80637059e35b2cd505389338c70b586ea6d9048350b6",
    "darwin-arm64": "8940273c9f7dcf6d4fb9a3ba4a351a5a4aafd21633f34dc10a073b465f4cd944",
}


def install(target):
    system = platform.system().lower()
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower())
    flavor = system + "-" + str(arch)
    if flavor not in DIGESTS:
        raise RuntimeError("Oyster 自动安装仅支持 Linux/macOS 的 amd64/arm64")
    target = Path(target)
    marker = target.with_suffix(".version")
    if target.is_file() and marker.is_file() and marker.read_text().strip() == VERSION:
        print("Oyster 已安装：" + VERSION)
        return
    url = "https://github.com/pearl-research-labs/pearl/releases/download/{0}/pearl-{1}-{0}.tar.gz".format(VERSION, flavor)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="minerhubx-oyster-") as temp:
        archive = Path(temp) / "release.tar.gz"
        digest = hashlib.sha256()
        total = 0
        request = urllib.request.Request(url, headers={"User-Agent": "MinerHubX-Wallet-Installer"})
        with urllib.request.urlopen(request, timeout=180) as source, archive.open("wb") as output:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 500 * 1024 * 1024:
                    raise RuntimeError("官方发布包大小异常")
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != DIGESTS[flavor]:
            raise RuntimeError("Oyster 发布包 SHA-256 不匹配，拒绝安装")
        with tarfile.open(archive, "r:gz") as package:
            members = [m for m in package.getmembers() if m.name in ("oyster", "./oyster") and m.isfile()]
            if len(members) != 1:
                raise RuntimeError("官方发布包缺少 Oyster 可执行文件")
            temp_binary = target.with_name(".oyster-install.tmp")
            try:
                with package.extractfile(members[0]) as source, temp_binary.open("wb") as output:
                    shutil.copyfileobj(source, output)
                os.chmod(temp_binary, 0o755)
                os.replace(temp_binary, target)
                marker.write_text(VERSION + "\n")
            finally:
                if temp_binary.exists():
                    temp_binary.unlink()
    print("Oyster 已安装，SHA-256 校验通过：" + VERSION)


if __name__ == "__main__":
    install(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent / "bin" / "oyster")
