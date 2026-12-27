"""Archive the exact Qt sources that accompany the Windows portable app."""

import argparse
import hashlib
import time
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZIP_STORED, ZipFile


QT_SUBMODULES = "archive/qt/6.11/6.11.2/submodules"
PYSIDE_SOURCES = "official_releases/QtForPython/pyside6/PySide6-6.11.2-src"
SOURCES = {
    f"{QT_SUBMODULES}/qtwebengine-everywhere-src-6.11.2.tar.xz":
        "6101c1aa00ff933d1b65ee5d167f76e8d71b9ac5b378b0111277723ebda7c163",
    f"{QT_SUBMODULES}/qtwebchannel-everywhere-src-6.11.2.tar.xz":
        "feb3149758bda887f0c292656194812dd2c227595badc8fbdeb2fb2311c5575f",
    f"{QT_SUBMODULES}/qtdeclarative-everywhere-src-6.11.2.tar.xz":
        "215b7b70517e380123eabc6b92243f3c47b6f016a91d126057dbe53551c6b430",
    f"{QT_SUBMODULES}/qtpositioning-everywhere-src-6.11.2.tar.xz":
        "d8cf15ad43a3b1520adac64cec5900028525cf75f01a4c82a0002e7ac1ae7499",
    f"{QT_SUBMODULES}/qttranslations-everywhere-src-6.11.2.tar.xz":
        "021684c1a7937a9fabc3b056a6698ad5978794caf9ac190fd6cc11399e67c014",
    f"{QT_SUBMODULES}/qttools-everywhere-src-6.11.2.tar.xz":
        "9ea75af35c512f7e09e61c8c3af3997f13b4d43bb099cf43fcec470126b4041e",
    f"{QT_SUBMODULES}/qtshadertools-everywhere-src-6.11.2.tar.xz":
        "805046b8b7757665586890b375940047e874ae3ab00adb6d3f2b38fc6b200b1c",
    f"{QT_SUBMODULES}/qtwebsockets-everywhere-src-6.11.2.tar.xz":
        "2bfe25c383c37f7690e3c59b02c9907d2744cf8527b1f3f1fc2c785b2ff3c9a3",
    f"{QT_SUBMODULES}/qtbase-everywhere-src-6.11.2.tar.xz":
        "5b2e00eccaf5a4d8c14134ffa0ea8dfd0a35ae1ffc7f8d87fa4305a1ed23cf22",
    f"{QT_SUBMODULES}/qtsvg-everywhere-src-6.11.2.tar.xz":
        "d594337feca84c26fb67fe87b85e6a5c12fda404b611d905f9d138210c311876",
    f"{QT_SUBMODULES}/qtimageformats-everywhere-src-6.11.2.tar.xz":
        "cecd8900f34b6550076309bc94f62f828008b633a4239e0a08c86788f41001f8",
    f"{PYSIDE_SOURCES}/pyside-setup-everywhere-src-6.11.2.tar.xz":
        "cba47efbaad1bedd529725cbc14e21f156c7a19366f07b3edfbb076ffd7afdf8",
}
MIRRORS = ("https://download.qt.io", "https://qt.mirror.constant.com", "https://ftp.fau.de/qtproject")


def download(path: str, digest: str, directory: Path) -> Path:
    target = directory / path.rsplit("/", 1)[1]
    for mirror in MIRRORS:
        url = f"{mirror}/{path}"
        try:
            with urlopen(Request(url, headers={"User-Agent": "AtlasDesk-source-archive"}), timeout=100) as response:
                with target.open("wb") as stream:
                    copyfileobj(response, stream)
            with target.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual == digest:
                return target
            print(f"Checksum mismatch at {url}", flush=True)
        except (OSError, URLError) as exc:
            print(f"Download failed at {url}: {exc}", flush=True)
        time.sleep(1)
    raise RuntimeError(f"Could not verify the Qt source archive {target.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    output = parser.parse_args().destination
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix="qt-source-") as temporary:
        folder = Path(temporary)
        downloaded = [download(path, digest, folder) for path, digest in SOURCES.items()]
        sha = "".join(f"{digest}  {path.rsplit('/', 1)[1]}\n" for path, digest in SOURCES.items())
        with ZipFile(output, "w", compression=ZIP_STORED) as archive:
            for path in downloaded:
                archive.write(path, path.name)
            archive.writestr("SHA256SUMS.txt", sha)


if __name__ == "__main__":
    main()
