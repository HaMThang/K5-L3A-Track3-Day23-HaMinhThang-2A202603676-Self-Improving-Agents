import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict) or "tasks" not in lock:
        raise EvidenceError("Thiếu thông tin lock.tasks")
    lock_tasks = lock["tasks"]
    if not lock_tasks:
        raise EvidenceError("Danh sách tasks trong lock rỗng")

    expected_ids = set(lock_tasks.keys())
    if len(base) != len(expected_ids) or len(cand) != len(expected_ids):
        raise EvidenceError("Số lượng dòng trace không khớp lock")

    by_branch: dict[str, dict[str, dict]] = {}
    run_meta: set[tuple] = set()

    for expected_version, expected_cfg_key, rows in (
        ("v0", "base_hash", base),
        ("v1", "cand_hash", cand),
    ):
        branch_map: dict[str, dict] = {}
        expected_cfg_hash = lock.get(expected_cfg_key)
        for raw in rows:
            if not isinstance(raw, dict):
                raise EvidenceError("Dòng trace không phải object")
            try:
                TraceRow.from_dict(raw)
            except (TypeError, ValueError, KeyError) as exc:
                raise EvidenceError(f"Trace không đúng schema: {exc}") from exc

            tid = raw["task_id"]
            if tid not in lock_tasks:
                raise EvidenceError(f"task_id ngoài lock: {tid}")
            if tid in branch_map:
                raise EvidenceError(f"Trùng task_id {tid} ở nhánh {expected_version}")

            if raw["split"] != "val":
                raise EvidenceError(f"split phải là 'val', nhận '{raw['split']}'")
            if raw["version"] != expected_version:
                raise EvidenceError(f"version phải là '{expected_version}', nhận '{raw['version']}'")
            if raw["config_hash"] != expected_cfg_hash:
                raise EvidenceError(f"config_hash không khớp {expected_cfg_key} ở {tid}")

            meta = lock_tasks[tid]
            if raw["task_hash"] != meta.get("sha256"):
                raise EvidenceError(f"task_hash không khớp ở {tid}")
            if raw["family"] != meta.get("family"):
                raise EvidenceError(f"family không khớp ở {tid}")
            if raw["protected"] is not meta.get("protected"):
                raise EvidenceError(f"protected không khớp ở {tid}")
            if raw["evaluator_hash"] != lock.get("evaluator_hash"):
                raise EvidenceError(f"evaluator_hash không khớp ở {tid}")
            if raw["budget_hash"] != lock.get("budget_hash"):
                raise EvidenceError(f"budget_hash không khớp ở {tid}")
            if raw["lock_hash"] != lock.get("lock_hash"):
                raise EvidenceError(f"lock_hash không khớp ở {tid}")

            call_ids = raw["usage"].get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or not all(isinstance(c, str) and c for c in call_ids)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {tid}")

            run_meta.add((raw["mode"], raw["model"], raw["seed"], raw["run_id"]))
            branch_map[tid] = raw

        if set(branch_map.keys()) != expected_ids:
            raise EvidenceError(f"Tập task_id nhánh {expected_version} không khớp lock")
        by_branch[expected_version] = branch_map

    if len(run_meta) != 1:
        raise EvidenceError("Hai nhánh không cùng (mode, model, seed, run_id)")

    for i, tid in enumerate(sorted(expected_ids)):
        p0 = by_branch["v0"][tid]["pair_order"]
        p1 = by_branch["v1"][tid]["pair_order"]
        if type(p0) is not int or type(p1) is not int:
            raise EvidenceError(f"pair_order phải là số nguyên ở {tid}")
        exp0, exp1 = (2 * i, 2 * i + 1) if i % 2 == 0 else (2 * i + 1, 2 * i)
        if p0 != exp0 or p1 != exp1:
            raise EvidenceError(f"pair_order không khớp thứ tự xen kẽ ở {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    base_dict = {row["task_id"]: row for row in base}
    cand_dict = {row["task_id"]: row for row in cand}
    for task_id in sorted(base_dict.keys()):
        base_row = base_dict[task_id]
        cand_row = cand_dict[task_id]
        base_passed = bool(base_row["passed"])
        cand_passed = bool(cand_row["passed"])
        is_prot = task_id in protected
        if base_passed and cand_passed:
            table["n11"] += 1
        elif not base_passed and not cand_passed:
            table["n00"] += 1
        elif not base_passed and cand_passed:
            table["b"] += 1
            table["flips"].append({
                "task_id": task_id,
                "family": base_row["family"],
                "direction": "b",
                "protected": is_prot,
            })
        else:
            table["c"] += 1
            if is_prot:
                table["c_protected"] += 1
            table["flips"].append({
                "task_id": task_id,
                "family": base_row["family"],
                "direction": "c",
                "protected": is_prot,
            })
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    total = sum(math.comb(m, i) for i in range(k + 1))
    return min(1.0, 2.0 * total / (2 ** m))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Mức tăng ròng b - c = {net_gain} nhỏ hơn ngưỡng {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Số bài protected bị làm hỏng c_protected = {stats['c_protected']} vượt ngưỡng {prereg['max_protected_broken']}"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng critical = {stats['critical']} vượt ngưỡng {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng {prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance", False):
        p_val = stats["p_value"]
        if p_val > prereg["alpha"]:
            reasons.append(f"McNemar p = {p_val:.4f} lớn hơn alpha = {prereg['alpha']}")
    decision = "ACCEPT" if not reasons else "REJECT"
    return decision, reasons
