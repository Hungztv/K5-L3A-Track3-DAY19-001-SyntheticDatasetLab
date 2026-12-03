"""MiniShop-SQL Environment: reset(seed) + actions + step(action) + verify(state)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .schema import build_database, get_schema_summary
from .tasks import SQLTask, TASKS, get_task_by_id
from .verifier import VerifyResult, execute_readonly, verify_strict


@dataclass
class EnvState:
    task: SQLTask
    schema_text: str
    done: bool = False
    submitted_output: Optional[str] = None
    trajectory: List[Dict[str, Any]] = field(default_factory=list)


class MiniShopSQLEnv:
    """Deterministic SQLite Text-to-SQL environment."""

    ACTIONS = ("inspect_sql", "submit_sql")

    def __init__(self) -> None:
        self._conn = None
        self.state: Optional[EnvState] = None

    def reset(self, task_id: str) -> Dict[str, Any]:
        """Reset environment deterministically to the given task_id (using its fixed seed)."""
        if self._conn is not None:
            self._conn.close()
        task = get_task_by_id(task_id)
        self._conn = build_database(task.seed)
        schema_text = get_schema_summary(self._conn)
        self.state = EnvState(task=task, schema_text=schema_text)
        return {
            "task_id": task.task_id,
            "seed": task.seed,
            "difficulty": task.difficulty,
            "schema": schema_text,
            "question": task.question,
            "expected_columns": task.expected_columns,
            "order_sensitive": task.order_sensitive,
        }

    def step(self, action: str, payload: str) -> Dict[str, Any]:
        """Execute an action ('inspect_sql' or 'submit_sql') and record it in the trajectory."""
        if self.state is None or self._conn is None:
            raise RuntimeError("Call reset(task_id) before step().")
        if action not in self.ACTIONS:
            raise ValueError(f"Unknown action '{action}'. Allowed: {self.ACTIONS}")

        if action == "inspect_sql":
            rows, err, tables = execute_readonly(self._conn, payload)
            obs = {
                "action": action,
                "sql": payload,
                "error": err,
                "rows_preview": rows[:5] if rows is not None else None,
                "row_count": len(rows) if rows is not None else 0,
                "tables_read": sorted(tables),
            }
            self.state.trajectory.append(obs)
            return obs

        # action == "submit_sql"
        self.state.submitted_output = payload
        self.state.done = True
        result = self.verify()
        obs = {
            "action": action,
            "raw_output": payload,
            "extracted_sql": result.extracted_sql,
            "passed": result.passed,
            "reason": result.reason,
        }
        self.state.trajectory.append(obs)
        return obs

    def verify(self) -> VerifyResult:
        """Verify the current submitted state using verify_strict."""
        if self.state is None:
            raise RuntimeError("Call reset(task_id) before verify().")
        if self.state.submitted_output is None:
            return VerifyResult(False, "no_submission", "")
        return verify_strict(self.state.submitted_output, self.state.task)

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


def verify_all_reference_solutions() -> List[Dict[str, Any]]:
    """Sanity-check that every task's reference SQL passes verify_strict on both DBs."""
    report = []
    env = MiniShopSQLEnv()
    try:
        for task in TASKS:
            env.reset(task.task_id)
            env.step("submit_sql", f"```sql\n{task.reference_sql}\n```")
            res = env.verify()
            report.append(
                {
                    "task_id": task.task_id,
                    "difficulty": task.difficulty,
                    "passed": res.passed,
                    "reason": res.reason,
                    "primary_rows": res.details.get("primary_rows"),
                    "perturbed_rows": res.details.get("perturbed_rows"),
                }
            )
    finally:
        env.close()
    return report
