import json
import re
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if max_cards < 0:
        raise ValueError("max_cards must be non-negative")
    for cluster in clusters:
        if cluster.get("split") != "dev":
            raise ValueError("Only dev split allowed")

    limit = min(3, max_cards)
    cards = []
    for cluster in clusters[:limit]:
        events = []
        for item in cluster.get("evidence", []):
            if isinstance(item, dict):
                if item.get("split", "dev") != "dev":
                    raise ValueError("Only dev split allowed")
                ev = item.get("event", item) if isinstance(item.get("event"), dict) else item
                events.append({
                    "suite": ev.get("suite"),
                    "passed": ev.get("passed"),
                    "attempt": ev.get("attempt"),
                    "failed_tags": ev.get("failed_tags", []),
                })
        cards.append({
            "key": cluster.get("key"),
            "count": len(cluster.get("task_ids", [])),
            "events": events,
        })

    config_dir = Path(config_dir)
    config: dict[str, str] = {}
    for item in sorted(config_dir.rglob("*")):
        if not item.is_file() or "__pycache__" in item.parts:
            continue
        rel = item.relative_to(config_dir).as_posix()
        if rel in ("system_prompt.md", "memory.jsonl") or (rel.startswith("skills/") and rel.endswith(".md")):
            config[rel] = item.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": "You propose exactly one focused configuration change as a JSON Proposal based on dev failure clusters.",
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise ValueError("Output directory already exists")
    if not proposal.content or not proposal.content.strip():
        raise ValueError("Proposal content must not be empty")

    target_rel = proposal.target_file
    if proposal.change_type == "edit_prompt":
        if target_rel != "system_prompt.md":
            raise ValueError("edit_prompt must target system_prompt.md")
        before = (base_dir / target_rel).read_text(encoding="utf-8")
        after = proposal.content
        if after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
            raise ValueError("edit_prompt produced no change")
    elif proposal.change_type == "add_skill":
        if not re.fullmatch(r"skills/[\w-]+\.md", target_rel):
            raise ValueError("add_skill must target skills/<name>.md")
        if (base_dir / target_rel).exists():
            raise ValueError("Skill already exists")
        before = ""
        after = proposal.content
    elif proposal.change_type == "add_memory":
        if target_rel != "memory.jsonl":
            raise ValueError("add_memory must target memory.jsonl")
        lines = [ln.strip() for ln in proposal.content.strip().splitlines() if ln.strip()]
        if not (1 <= len(lines) <= 5):
            raise ValueError("add_memory must add 1 to 5 lines")
        for ln in lines:
            obj = json.loads(ln)
            if not isinstance(obj, dict):
                raise ValueError("Each memory line must be a JSON object")
        before = (base_dir / target_rel).read_text(encoding="utf-8")
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + "\n".join(lines) + "\n"
        if after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
            raise ValueError("add_memory produced no change")
    else:
        raise ValueError(f"Unknown change_type: {proposal.change_type}")

    shutil.copytree(base_dir, out_dir, ignore=shutil.ignore_patterns("__pycache__"))
    target_path = out_dir / target_rel
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(after, encoding="utf-8", newline="\n")
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
