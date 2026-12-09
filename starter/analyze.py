from dataclasses import dataclass
import json
import re


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("Invalid JSON in trace file") from exc
            if not isinstance(row, dict):
                raise ValueError("Trace row must be a JSON object")
            if row.get("split") != "dev":
                raise SplitError("Only dev split allowed")
            rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if min_size < 1:
        raise ValueError("min_size must be at least 1")
    clusters: dict[str, Cluster] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("Only dev split allowed")
        if row.get("passed") is not False:
            continue
        task_id = row.get("task_id")
        family = row.get("family")
        if not task_id or not family:
            continue
        events = [
            ev for ev in (row.get("events") or [])
            if isinstance(ev, dict) and (ev.get("type") == "test_result" or "suite" in ev)
        ]
        tags = row.get("failed_tags") or []
        if not tags:
            for ev in events:
                if not ev.get("passed") and ev.get("failed_tags"):
                    tags = ev["failed_tags"]
                    break
        if not tags:
            continue
        key = f"{family}:{tags[0]}"
        if key not in clusters:
            clusters[key] = Cluster(key=key, task_ids=[], evidence=[])
        cluster = clusters[key]
        if task_id not in cluster.task_ids:
            cluster.task_ids.append(task_id)
            for ev in events:
                cluster.evidence.append({"task_id": task_id, "split": "dev", "event": ev})
    result = [c for c in clusters.values() if len(c.task_ids) >= min_size and len(c.evidence) >= 2]
    result.sort(key=lambda c: (-len(c.task_ids), c.key))
    return result
