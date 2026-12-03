"""Generate synthetic Text-to-SQL rollouts with a local open-source LLM and filter via verify_strict."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from .env import MiniShopSQLEnv
from .tasks import TASKS

DEFAULT_MODEL = "Qwen/Qwen2.5-Coder-0.5B-Instruct"

SYSTEM_PROMPT = (
    "You are an expert SQLite assistant. "
    "Given the SQLite schema and a question, respond with ONLY a single valid SQLite SELECT query "
    "inside one ```sql ... ``` code block. Do not include any explanation or multiple queries."
)


def build_user_prompt(obs: Dict[str, Any]) -> str:
    cols = ", ".join(obs["expected_columns"])
    order_note = (
        "Row ordering matters — include the exact ORDER BY requested."
        if obs["order_sensitive"]
        else "Row ordering does not matter."
    )
    return (
        f"Schema:\n```sql\n{obs['schema']}\n```\n\n"
        f"Question: {obs['question']}\n"
        f"Expected output columns ({len(obs['expected_columns'])}): {cols}\n"
        f"Note: {order_note}\n"
        "Return ONLY one ```sql ... ``` block containing a single read-only SELECT query."
    )


def run_generation(
    model_id: str = DEFAULT_MODEL,
    k_rollouts: int = 4,
    temperature: float = 0.8,
    top_p: float = 0.95,
    max_new_tokens: int = 110,
    out_dir: Path = Path("dataset"),
) -> None:
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading model: {model_id} (CPU, float32)...", flush=True)
    t_load = time.time()
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    model = AutoModelForCausalLM.from_pretrained(model_id, dtype=torch.float32)
    model.eval()
    print(f"Model loaded in {time.time() - t_load:.1f}s", flush=True)

    env = MiniShopSQLEnv()
    raw_records: List[Dict[str, Any]] = []
    kept_records: List[Dict[str, Any]] = []
    rejected_records: List[Dict[str, Any]] = []
    by_task: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}

    t_all = time.time()
    try:
        for task_idx, task in enumerate(TASKS, start=1):
            obs = env.reset(task.task_id)
            user_prompt = build_user_prompt(obs)
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ]
            chat_text = tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            inputs = tokenizer([chat_text], return_tensors="pt")
            prompt_len = inputs.input_ids.shape[1]

            by_task[task.task_id] = {"pass": [], "fail": []}
            seen_pass_sqls = set()

            # Generate K rollouts in one batched call per task (much faster on CPU)
            gen_seed = task.seed * 100
            torch.manual_seed(gen_seed)
            t0 = time.time()
            with torch.no_grad():
                out_ids = model.generate(
                    **inputs,
                    max_new_tokens=max_new_tokens,
                    do_sample=True,
                    temperature=temperature,
                    top_p=top_p,
                    num_return_sequences=k_rollouts,
                    pad_token_id=tokenizer.eos_token_id,
                )
            batch_latency = round((time.time() - t0) / k_rollouts, 3)

            for r_idx in range(k_rollouts):
                raw_output = tokenizer.decode(
                    out_ids[r_idx][prompt_len:], skip_special_tokens=True
                ).strip()

                env.reset(task.task_id)
                env.step("submit_sql", raw_output)
                vres = env.verify()

                rec: Dict[str, Any] = {
                    "task_id": task.task_id,
                    "seed": task.seed,
                    "difficulty": task.difficulty,
                    "rollout_idx": r_idx,
                    "generation_seed": gen_seed,
                    "model_id": model_id,
                    "temperature": temperature,
                    "top_p": top_p,
                    "question": task.question,
                    "prompt": user_prompt,
                    "raw_output": raw_output,
                    "extracted_sql": vres.extracted_sql,
                    "passed": vres.passed,
                    "reason": vres.reason,
                    "details": vres.details,
                    "latency_sec": batch_latency,
                }
                raw_records.append(rec)

                if vres.passed:
                    norm_sql = " ".join(vres.extracted_sql.split()).lower()
                    is_unique = norm_sql not in seen_pass_sqls
                    seen_pass_sqls.add(norm_sql)
                    kept_rec = {
                        "task_id": task.task_id,
                        "difficulty": task.difficulty,
                        "rollout_idx": r_idx,
                        "is_unique_sql_for_task": is_unique,
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": user_prompt},
                            {"role": "assistant", "content": f"```sql\n{vres.extracted_sql}\n```"},
                        ],
                        "extracted_sql": vres.extracted_sql,
                        "verifier_reason": vres.reason,
                    }
                    kept_records.append(kept_rec)
                    by_task[task.task_id]["pass"].append(rec)
                else:
                    rej_rec = {
                        "task_id": task.task_id,
                        "difficulty": task.difficulty,
                        "rollout_idx": r_idx,
                        "question": task.question,
                        "raw_output": raw_output,
                        "extracted_sql": vres.extracted_sql,
                        "reason": vres.reason,
                        "details": vres.details,
                    }
                    rejected_records.append(rej_rec)
                    by_task[task.task_id]["fail"].append(rec)

            p_cnt = len(by_task[task.task_id]["pass"])
            print(
                f"[{task_idx:02d}/{len(TASKS)}] {task.task_id} ({task.difficulty:6s}) -> "
                f"PASS {p_cnt}/{k_rollouts} ({batch_latency:.2f}s/rollout)",
                flush=True,
            )
    finally:
        env.close()

    # Build DPO preference pairs from tasks that have BOTH PASS and FAIL rollouts
    dpo_pairs: List[Dict[str, Any]] = []
    for task in TASKS:
        passes = by_task[task.task_id]["pass"]
        fails = by_task[task.task_id]["fail"]
        if passes and fails:
            # Pick shortest verified SQL as chosen, first failed rollout as rejected
            chosen = min(passes, key=lambda r: len(r["extracted_sql"]))
            rejected = fails[0]
            dpo_pairs.append(
                {
                    "task_id": task.task_id,
                    "difficulty": task.difficulty,
                    "prompt": chosen["prompt"],
                    "chosen": f"```sql\n{chosen['extracted_sql']}\n```",
                    "rejected": rejected["raw_output"],
                    "rejected_reason": rejected["reason"],
                }
            )

    def _write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
        with path.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    _write_jsonl(out_dir / "raw_rollouts.jsonl", raw_records)
    _write_jsonl(out_dir / "kept.jsonl", kept_records)
    _write_jsonl(out_dir / "rejected.jsonl", rejected_records)
    _write_jsonl(out_dir / "dpo_pairs.jsonl", dpo_pairs)

    elapsed = round(time.time() - t_all, 1)
    print(
        f"\nDone in {elapsed}s | total={len(raw_records)} | kept(PASS)={len(kept_records)} "
        f"| rejected(FAIL)={len(rejected_records)} | dpo_pairs={len(dpo_pairs)}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate and filter MiniShop-SQL dataset.")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--k", type=int, default=4, help="Number of rollouts per task")
    parser.add_argument("--temperature", type=float, default=0.8)
    parser.add_argument("--top-p", type=float, default=0.95)
    parser.add_argument("--out-dir", type=Path, default=Path("dataset"))
    args = parser.parse_args()
    run_generation(
        model_id=args.model,
        k_rollouts=args.k,
        temperature=args.temperature,
        top_p=args.top_p,
        out_dir=args.out_dir,
    )


if __name__ == "__main__":
    main()
