"""Reviewed mini source distribution. No code in the input ZIP is imported."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_STORED

from .spec import check
from . import epdk, ota

PROVENANCE = "pdks/mini/provenance.json"
POLICY_HASH = "adcafcb2e9e786fd6b00320d61c1fc884e66215671b62fb83bf39aa7db179d62"
LICENSE_HASH = "0966ff16a5b6041f836772d94e2bc77eadbc5371cacc2e3f7f5022b6ab2f8c67"
SCRIPT = "tools/accept-pdk.sh"
INDEX = "SHA256SUMS"
LIMIT = 16 * 1024 * 1024
PRIVATE = re.compile(
    r"/(?:home|Users|EDA|mnt|data|scratch|root)/|-----BEGIN [ A-Z]*PRIVATE KEY-----",
    re.I,
)


def _hash(data):
    return sha256(data).hexdigest()


def _approved(raw):
    check(_hash(raw) == POLICY_HASH, "unreviewed provenance.json")
    policy = json.loads(raw)
    paths = set(policy["source_files"]) | {PROVENANCE}
    return paths, policy["definition_sha256"]


def _verify(files):
    allowed, definition = _approved(files.get(PROVENANCE, b""))
    check(files.keys() == allowed, "source list differs from reviewed files")
    check(_hash(files["LICENSE"]) == LICENSE_HASH, "MIT license changed")
    for name, data in files.items():
        if name.endswith(".png"):
            check(
                len(data) > 64 and data[:8] == b"\x89PNG\r\n\x1a\n",
                "invalid PNG asset in " + name,
            )
            continue
        text = data.decode("utf-8")
        check(
            text.strip() and "\x00" not in text and not PRIVATE.search(text),
            "empty, binary or private content in " + name,
        )
        if name == "pdks/mini/pdk.json":
            check(_hash(data) == definition, "unreviewed PDK definition")
    return "".join(f"{_hash(files[n])}  {n}\n" for n in sorted(files)).encode()


def _mode(name):
    return 0o755 if name in (SCRIPT, "tools/oa2epdk.py") else 0o644


def _summary(raw, files):
    return dict(license="MIT", pdk="mini", sha256=_hash(raw), files=len(files))


def package(root, pdk, destination):
    """Only explicitly reviewed paths may enter a local source archive."""
    check(pdk == root / "pdks/mini", "standalone ZIP packaging supports mini only")
    check(destination.suffix == ".zip", "expected .zip destination")

    def read(name):
        path = root / name
        check(
            path.resolve() == root.resolve() / name
            and path.is_file()
            and path.stat().st_size <= LIMIT,
            "not a regular source: " + name,
        )
        return path.read_bytes()

    paths, _ = _approved(read(PROVENANCE))
    for pattern in (
        "sdk/*.py",
        "tests/test*.py",
        "tools/oa2epdk.py",
        "pdks/mini/requests/*.json",
        "pdks/mini/manual/**/*",
        "pdks/mini/oa/*",
        "pdks/mini/oa/skill/**/*",
        "pdks/mini/oa/models/**/*",
        "pdks/mini/oa/Calibre/**/*",
        "pdks/mini/oa/mini/*.il",
        "pdks/mini/ted/**/*",
        "pdks/mini/epdk/**/*",
        "pdks/mini/qa/**/*",
    ):
        for path in root.glob(pattern):
            if (
                path.is_relative_to(pdk)
                and path.relative_to(pdk).as_posix() in ota.NATIVE
            ):
                continue
            if path.is_relative_to(pdk / "epdk") and epdk.is_native_rel(
                path.relative_to(pdk / "epdk").as_posix()
            ):
                continue
            if not path.is_dir():
                check(
                    path.relative_to(root).as_posix() in paths,
                    "unreviewed input " + path.name,
                )
    files = {n: read(n) for n in sorted(paths)}
    index = _verify(files)
    buffer = BytesIO()
    with ZipFile(buffer, "w") as z:
        for name, data in [*files.items(), (INDEX, index)]:
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = (0o100000 | _mode(name)) << 16
            z.writestr(info, data)
    raw = buffer.getvalue()
    check(len(raw) <= LIMIT, "archive size limit exceeded")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as d:
        tmp = Path(d) / "archive.zip"
        tmp.write_bytes(raw)
        tmp.replace(destination)
    return _summary(raw, files)


def install(archive, destination):
    """Check every member before staging regular files in an empty directory."""
    check(
        not destination.is_symlink()
        and (
            not destination.exists()
            or (destination.is_dir() and not any(destination.iterdir()))
        ),
        "destination must be absent or empty",
    )
    check(archive.stat().st_size <= LIMIT, "archive size limit exceeded")
    raw = archive.read_bytes()
    try:
        with ZipFile(BytesIO(raw)) as z:
            infos = z.infolist()
            check(
                len(infos) == len(set(z.namelist())) and PROVENANCE in z.namelist(),
                "missing provenance or duplicate path",
            )
            check(
                sum(i.file_size for i in infos) <= LIMIT, "unpacked size limit exceeded"
            )
            for i in infos:
                check(
                    i.orig_filename == i.filename
                    and i.compress_type == ZIP_STORED
                    and not i.flag_bits & 1
                    and i.external_attr >> 16 == 0o100000 | _mode(i.filename),
                    "invalid entry " + i.filename,
                )
            paths, _ = _approved(z.read(PROVENANCE))
            check(set(z.namelist()) == paths | {INDEX}, "unexpected archive member")
            files = {n: z.read(n) for n in sorted(paths)}
            check(z.read(INDEX) == _verify(files), "source checksum mismatch")
    except BadZipFile as e:
        raise ValueError("invalid archive") from e
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as d:
        tree = Path(d) / "source"
        for name, data in files.items():
            path = tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(_mode(name))
        tree.rename(destination)
    return _summary(raw, files)
