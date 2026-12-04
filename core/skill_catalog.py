"""Read-only skill catalog and draft validation (plan 14N)."""
from __future__ import annotations

import hashlib
import os
import re

import yaml

from engine import FRONTMATTER

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_DRAFT_BYTES = 20 * 1024 * 1024
MAX_SKILL_LINES = 500
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)|`((?:references|scripts|assets)/[^\s`]+)`")


def fingerprint(directory: str) -> str:
    """Fingerprint every visible file, including relative names, in stable order."""
    digest = hashlib.sha256()
    for base, dirs, files in os.walk(directory):
        if any(os.path.islink(os.path.join(base, child)) for child in dirs):
            raise ValueError("심볼릭 링크를 포함할 수 없습니다")
        dirs[:] = sorted(dirs)
        for name in sorted(files):
            if name == ".assets-manager.yaml" and base == directory:
                continue
            path = os.path.join(base, name)
            if os.path.islink(path):
                raise ValueError("심볼릭 링크를 포함할 수 없습니다")
            rel = os.path.relpath(path, directory).replace("\\", "/")
            digest.update(rel.encode("utf-8") + b"\0")
            with open(path, "rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
    return digest.hexdigest()


def catalog(lib, skill_id: str) -> dict:
    node = lib.nodes[skill_id]
    if node["type"] != "skill":
        raise KeyError(skill_id)
    directory = lib.abspath(node["dir"])
    origin = node.get("origin") or {}
    warnings = []
    if not node.get("description"):
        warnings.append("설명이 없습니다")
    try:
        current = fingerprint(directory)
    except (OSError, ValueError) as exc:
        current = None
        warnings.append(str(exc))
    expected = origin.get("fingerprint")
    if expected and current != expected:
        warnings.append("등록된 원본 지문과 다릅니다")
    return {
        "id": skill_id, "name": node.get("name") or skill_id,
        "description": node.get("description") or "", "path": node["path"],
        "files": node.get("files") or [], "used_by": sorted(lib.users(skill_id)),
        "source": origin.get("source") or "미확인",
        "commit": origin.get("commit"), "fingerprint": current,
        "locked": bool(origin.get("locked")), "warnings": warnings,
    }


def lint(directory: str, expected_id: str) -> dict:
    """Errors block apply; quality warnings need human review."""
    errors, warnings, files = [], [], []
    root = os.path.realpath(directory)
    total = 0
    for base, dirs, names in os.walk(directory):
        dirs[:] = sorted(dirs)
        for name in sorted(dirs + names):
            path = os.path.join(base, name)
            try:
                inside = os.path.commonpath((root, os.path.realpath(path))) == root
            except ValueError:
                inside = False
            if os.path.islink(path) or not inside:
                errors.append(f"경로 탈출 또는 심볼릭 링크: {name}")
        for name in sorted(names):
            path = os.path.join(base, name)
            if os.path.islink(path):
                continue
            rel = os.path.relpath(path, directory).replace("\\", "/")
            files.append(rel)
            size = os.path.getsize(path)
            total += size
            if size > MAX_FILE_BYTES:
                errors.append(f"파일 크기 초과: {rel}")
    if total > MAX_DRAFT_BYTES:
        errors.append("초안 폴더 크기 초과")
    skill_path = os.path.join(directory, "SKILL.md")
    if not os.path.isfile(skill_path):
        errors.append("SKILL.md가 없습니다")
        return {"errors": errors, "warnings": warnings, "files": files}
    try:
        with open(skill_path, encoding="utf-8-sig") as stream:
            content = stream.read()
        match = FRONTMATTER.match(content)
        meta = yaml.safe_load(match.group(1)) if match else None
        if (not isinstance(meta, dict) or not isinstance(meta.get("name"), str)
                or not isinstance(meta.get("description"), str) or not meta["description"].strip()):
            errors.append("SKILL.md에 name·description 프런트매터가 필요합니다")
        elif meta["name"] != expected_id:
            errors.append("SKILL.md name과 폴더 id가 다릅니다")
        if len(content.splitlines()) > MAX_SKILL_LINES:
            warnings.append("SKILL.md가 500줄을 넘습니다. 미리보기에서 사람 승인이 필요합니다")
        body = match.group(2) if match else content
        if not re.search(r"언제|사용|when|use", body, re.I):
            warnings.append("사용 조건을 확인하세요")
        if not re.search(r"입력|절차|단계|input|step", body, re.I):
            warnings.append("입력과 절차를 확인하세요")
        if not re.search(r"검증|확인|test|verify", body, re.I):
            warnings.append("검증 방법을 확인하세요")
        if re.search(r"오늘|이번에|today|this session", body, re.I):
            warnings.append("세션 기록 표현이 있는지 확인하세요")
        for match in LINK.finditer(body):
            target = (match.group(1) or match.group(2)).split("#", 1)[0]
            if "://" in target or target.startswith("#"):
                continue
            target = target.replace("%20", " ")
            resolved = os.path.realpath(os.path.join(directory, target))
            if os.path.commonpath((root, resolved)) != root or not os.path.isfile(resolved):
                errors.append(f"깨진 상대 참조: {target}")
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        errors.append(f"SKILL.md 형식 오류: {exc}")
    return {"errors": errors, "warnings": warnings, "files": files,
            "fingerprint": fingerprint(directory) if not errors else None}
