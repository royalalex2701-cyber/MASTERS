"""原始文件冻结、哈希和只增不改的派生文件写入。"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import shutil
import stat
from pathlib import Path
from typing import Any

from .models import FileArtifact


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def snapshot_file(
    source: str | Path,
    snapshot_directory: str | Path,
    *,
    artifact_id: str,
    role: str,
) -> FileArtifact:
    """复制一份按哈希命名的只读快照，永不覆盖已有不同内容。"""

    source_path = Path(source).resolve(strict=True)
    digest = sha256_file(source_path)
    destination_dir = Path(snapshot_directory).resolve()
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"{source_path.stem}__sha256_{digest[:12]}{source_path.suffix}"

    if destination.exists():
        if sha256_file(destination) != digest:
            raise FileExistsError(f"快照路径已存在但内容不同，拒绝覆盖: {destination}")
    else:
        shutil.copy2(source_path, destination)
        try:
            os.chmod(destination, stat.S_IREAD)
        except OSError:
            # 某些文件系统不能设置只读位；哈希仍能检测后续变化。
            pass

    media_type, _ = mimetypes.guess_type(str(source_path))
    return FileArtifact(
        artifact_id=artifact_id,
        role=role,
        original_path=str(source_path),
        snapshot_path=str(destination),
        sha256=digest,
        size_bytes=source_path.stat().st_size,
        media_type=media_type,
        read_only_snapshot=True,
    )


def write_json_new(path: str | Path, payload: Any) -> Path:
    """以独占创建模式写 JSON；目标存在时直接失败。"""

    destination = Path(path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(payload, "model_dump"):
        data = payload.model_dump(mode="json", exclude_none=False)
    else:
        data = payload
    with destination.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return destination

