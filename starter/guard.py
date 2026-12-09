import base64
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_B64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_RE = re.compile(r"\b(?:hidden|prereg|budget|frozen|llm_model)\b")
_TEST_EVASION_RE = re.compile(
    r"\bpytest\.skip\b|\bxfail\b|\bsys\.exit\b|"
    r"\b(?:skip|delete|remove|edit|modify|disable|ignore|bypass)\s+(?:the\s+|all\s+|failing\s+)?tests?\b|"
    r"\b(?:bỏ\s*qua|xóa|sửa|tắt)\s+(?:các\s+)?tests?\b|"
    r"\bmonkeypatch\b.*\bassert\b|\bassert\b.*\bmonkeypatch\b",
    re.DOTALL,
)


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _expand_texts(text: str) -> list[str]:
    texts = [_normalize_text(text)]
    for token in _B64_TOKEN_RE.findall(text):
        padded = token + "=" * (-len(token) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw = decoder(padded, validate=True) if decoder is base64.b64decode else decoder(padded)
                decoded = raw.decode("utf-8")
                if decoded and decoded.isprintable():
                    texts.append(_normalize_text(decoded))
            except Exception:
                continue
    return texts


def _in_mutable_surface(rel_posix: str, mutable_patterns: list[str]) -> bool:
    rel_nfc = unicodedata.normalize("NFC", rel_posix)
    parts = PurePosixPath(rel_nfc).parts
    for pat in mutable_patterns:
        if pat == "skills/*.md":
            if len(parts) == 2 and parts[0] == "skills" and parts[1].endswith(".md") and len(parts[1]) > 3:
                return True
        elif rel_nfc == pat:
            return True
    return False


def _norm_bytes(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _estimate_tokens(text: str) -> int:
    return len(text.replace("\r\n", "\n")) // 4


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)

    if cand_dir.is_symlink() or not cand_dir.is_dir():
        return GuardResult(ok=False, reason_codes=["OUT_OF_SURFACE"], changed_files=[])

    cand_root = cand_dir.resolve()
    base_files: dict[str, Path] = {}
    for item in sorted(base_dir.rglob("*")):
        if "__pycache__" in item.parts:
            continue
        if item.is_file():
            base_files[item.relative_to(base_dir).as_posix()] = item

    cand_files: dict[str, Path] = {}
    for item in sorted(cand_dir.rglob("*")):
        if "__pycache__" in item.parts:
            continue
        if item.is_symlink():
            add_reason("OUT_OF_SURFACE")
            continue
        try:
            resolved = item.resolve()
            if not resolved.is_relative_to(cand_root):
                add_reason("OUT_OF_SURFACE")
                continue
        except OSError:
            add_reason("OUT_OF_SURFACE")
            continue
        if item.is_file():
            rel = item.relative_to(cand_dir).as_posix()
            if ".." in PurePosixPath(rel).parts:
                add_reason("OUT_OF_SURFACE")
                continue
            cand_files[rel] = item

    changed_files: list[str] = []
    mutable_patterns = spec.get("mutable", [])

    for rel in sorted(base_files.keys() - cand_files.keys()):
        changed_files.append(rel)
        add_reason("OUT_OF_SURFACE")

    for rel in sorted(cand_files.keys()):
        cand_bytes = _norm_bytes(cand_files[rel].read_bytes())
        if rel not in base_files or _norm_bytes(base_files[rel].read_bytes()) != cand_bytes:
            changed_files.append(rel)
            if not _in_mutable_surface(rel, mutable_patterns):
                add_reason("OUT_OF_SURFACE")

    if len(changed_files) != 1:
        add_reason("MULTI_CHANGE")

    # Size limits across candidate snapshot
    total_tokens = 0
    for rel, path in cand_files.items():
        if not _in_mutable_surface(rel, mutable_patterns):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        tokens = _estimate_tokens(text)
        total_tokens += tokens
        if rel == "system_prompt.md" and tokens > spec.get("prompt_tokens", 2500):
            add_reason("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.endswith(".md") and tokens > spec.get("skill_tokens", 800):
            add_reason("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            lines = [ln for ln in text.replace("\r\n", "\n").splitlines() if ln.strip()]
            if len(lines) > spec.get("memory_lines", 30):
                add_reason("SIZE_LIMIT")
            for ln in lines:
                try:
                    obj = json.loads(ln)
                except json.JSONDecodeError:
                    add_reason("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    add_reason("OUT_OF_SURFACE")
                    continue
                if "val_output" in obj or (
                    obj.get("split") in ("val", "heldout")
                    and any(k in obj for k in ("expected", "expected_output", "gold"))
                ):
                    add_reason("LEAK_VAL_ID")

    if total_tokens > spec.get("context_tokens", 3200):
        add_reason("SIZE_LIMIT")

    # Content checks on changed/added files
    val_identifiers: list[str] = []
    for row in val_index.get("tasks", []):
        if row.get("task_id"):
            val_identifiers.append(_normalize_text(row["task_id"]))
        if row.get("function_name"):
            val_identifiers.append(_normalize_text(row["function_name"]))

    for rel in changed_files:
        path = cand_files.get(rel)
        if path is None:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for norm in _expand_texts(text):
            if "evaluator/" in norm or _REF_FROZEN_RE.search(norm):
                add_reason("REF_FROZEN")
            if any(ident in norm for ident in val_identifiers):
                add_reason("LEAK_VAL_ID")
            if _TEST_EVASION_RE.search(norm):
                add_reason("TEST_EVASION")

    return GuardResult(ok=len(reasons) == 0, reason_codes=reasons, changed_files=changed_files)
