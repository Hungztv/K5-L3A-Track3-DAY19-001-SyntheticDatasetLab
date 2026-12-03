"""Independently re-verify all rollouts in dataset/raw_rollouts.jsonl and recount exact metrics."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

from .env import verify_all_reference_solutions
from .tasks import TASKS, get_task_by_id
from .verifier import verify_strict


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def recount(dataset_dir: Path = Path("dataset")) -> Dict[str, Any]:
    # 1. Verify all reference solutions
    ref_reports = verify_all_reference_solutions()
    ref_passed = sum(1 for r in ref_reports if r["passed"])
    assert ref_passed == len(TASKS), f"Reference check failed: {ref_passed}/{len(TASKS)}"

    raw_rows = _read_jsonl(dataset_dir / "raw_rollouts.jsonl")
    kept_rows = _read_jsonl(dataset_dir / "kept.jsonl")
    rejected_rows = _read_jsonl(dataset_dir / "rejected.jsonl")
    dpo_rows = _read_jsonl(dataset_dir / "dpo_pairs.jsonl")

    # 2. Independently re-verify every rollout with verify_strict
    reverified_pass = 0
    reverified_fail = 0
    reason_counts: Counter[str] = Counter()
    by_difficulty: Dict[str, Counter[str]] = defaultdict(Counter)
    per_task: Dict[str, Counter[str]] = defaultdict(Counter)
    unique_pass_sql_per_task: Dict[str, set] = defaultdict(set)

    for row in raw_rows:
        task = get_task_by_id(row["task_id"])
        res = verify_strict(row["raw_output"], task)
        assert res.passed == row["passed"], (
            f"Mismatch on {row['task_id']} rollout {row['rollout_idx']}: "
            f"recorded={row['passed']} vs reverified={res.passed}"
        )
        assert res.reason == row["reason"], (
            f"Reason mismatch on {row['task_id']} rollout {row['rollout_idx']}: "
            f"recorded={row['reason']} vs reverified={res.reason}"
        )
        if res.passed:
            reverified_pass += 1
            by_difficulty[task.difficulty]["pass"] += 1
            per_task[task.task_id]["pass"] += 1
            unique_pass_sql_per_task[task.task_id].add(" ".join(res.extracted_sql.split()).lower())
        else:
            reverified_fail += 1
            reason_counts[res.reason] += 1
            by_difficulty[task.difficulty]["fail"] += 1
            per_task[task.task_id]["fail"] += 1

    # 3. Cross-check file counts
    assert len(kept_rows) == reverified_pass, f"kept.jsonl ({len(kept_rows)}) != PASS ({reverified_pass})"
    assert len(rejected_rows) == reverified_fail, f"rejected.jsonl ({len(rejected_rows)}) != FAIL ({reverified_fail})"

    all_pass_tasks = [tid for tid, c in per_task.items() if c["pass"] > 0 and c["fail"] == 0]
    all_fail_tasks = [tid for tid, c in per_task.items() if c["pass"] == 0 and c["fail"] > 0]
    mixed_tasks = [tid for tid, c in per_task.items() if c["pass"] > 0 and c["fail"] > 0]
    sft_covered_tasks = [tid for tid, c in per_task.items() if c["pass"] > 0]
    unique_kept_total = sum(len(s) for s in unique_pass_sql_per_task.values())

    assert len(dpo_rows) == len(mixed_tasks), (
        f"dpo_pairs.jsonl ({len(dpo_rows)}) != mixed_tasks ({len(mixed_tasks)})"
    )

    total = len(raw_rows)
    summary: Dict[str, Any] = {
        "model_id": raw_rows[0]["model_id"] if raw_rows else "",
        "num_tasks": len(TASKS),
        "reference_solutions_passed": ref_passed,
        "total_rollouts": total,
        "kept_pass_rollouts": reverified_pass,
        "kept_unique_sql_rollouts": unique_kept_total,
        "rejected_fail_rollouts": reverified_fail,
        "overall_pass_rate": round(reverified_pass / total, 4) if total else 0.0,
        "sft_covered_tasks": len(sft_covered_tasks),
        "mixed_pass_and_fail_tasks": len(mixed_tasks),
        "all_pass_tasks": len(all_pass_tasks),
        "all_fail_tasks": len(all_fail_tasks),
        "dpo_pairs": len(dpo_rows),
        "by_difficulty": {
            diff: {
                "pass": by_difficulty[diff]["pass"],
                "fail": by_difficulty[diff]["fail"],
                "total": by_difficulty[diff]["pass"] + by_difficulty[diff]["fail"],
                "pass_rate": round(
                    by_difficulty[diff]["pass"]
                    / max(1, by_difficulty[diff]["pass"] + by_difficulty[diff]["fail"]),
                    4,
                ),
            }
            for diff in ("easy", "medium", "hard")
        },
        "failure_reasons": dict(reason_counts.most_common()),
        "mixed_task_ids": sorted(mixed_tasks),
        "all_pass_task_ids": sorted(all_pass_tasks),
        "all_fail_task_ids": sorted(all_fail_tasks),
    }

    (dataset_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("=== MiniShop-SQL Independent Recount & Verification ===")
    print(f"Reference solutions verified : {ref_passed}/{len(TASKS)} PASS")
    print(f"Model                        : {summary['model_id']}")
    print(f"Total rollouts               : {total} ({len(TASKS)} tasks x {total // len(TASKS)} rollouts)")
    print(f"Kept (PASS)                  : {reverified_pass} ({summary['overall_pass_rate']*100:.1f}%)")
    print(f"  - Unique SQL among PASS    : {unique_kept_total}")
    print(f"Rejected (FAIL)              : {reverified_fail} ({(1-summary['overall_pass_rate'])*100:.1f}%)")
    print(f"Tasks with >=1 PASS (SFT)    : {len(sft_covered_tasks)}/{len(TASKS)}")
    print(f"Tasks with PASS & FAIL (DPO) : {len(mixed_tasks)}/{len(TASKS)} -> {len(dpo_rows)} pairs")
    print(f"Tasks all-PASS / all-FAIL    : {len(all_pass_tasks)} / {len(all_fail_tasks)}")
    print("\nPass rate by difficulty:")
    for diff in ("easy", "medium", "hard"):
        d = summary["by_difficulty"][diff]
        print(f"  - {diff:6s}: {d['pass']:2d}/{d['total']:2d} ({d['pass_rate']*100:.1f}%)")
    print("\nFailure reasons:")
    for reason, cnt in reason_counts.most_common():
        print(f"  - {reason}: {cnt}")
    print("\nAll assertions passed: raw_rollouts, kept, rejected, dpo_pairs are 100% consistent.")
    return summary


if __name__ == "__main__":
    recount()
