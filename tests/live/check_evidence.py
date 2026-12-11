#!/usr/bin/env python3
"""Live: E6 must reject a run whose sealed task record was changed while its
graph history stayed intact (independent audit, 0.4.1). Against a running
Gleitzeit (GLEITZEIT_API_URL) and its Redis (REDIS_URL):

1. a world of causal_reference runs as a Gleitzeit run;
2. Planspiel's verification waits for the seal - graph and evidence verified;
3. one task's result is changed in Redis, as Gleitzeit's own evidence test does;
4. the graph still verifies, the evidence does not - the run is not verified,
   E6 names the changed task, and a dataset export from it fails closed.

    REDIS_URL=redis://localhost:6379 python tests/live/check_evidence.py
"""
import asyncio
import os
import sys

import redis.asyncio as aioredis
from gleitzeit.core import run_graph
from gleitzeit.core.sharding import default_sharding as sh

from planspiel.branch import verification_problem, verify_runs
from planspiel.workflow import encounter

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


async def tamper(workflow_id: str, task_name: str) -> None:
    r = aioredis.from_url(REDIS_URL)
    try:
        graph = await run_graph.load(r, workflow_id)
        key = sh.get_task_key(graph.id_of(task_name), workflow_id).encode()
        await r.hset(key, "result", '{"tampered": true}')
    finally:
        await r.aclose()


def main() -> int:
    run = encounter.run(3, "treat_all", None, None, None, None, 90, "causal_reference", {"patients": 2},
                        timeout=600)
    wid = run.workflow_id
    assert run.status in ("completed", "completed_with_warnings"), run.status
    clean = asyncio.run(verify_runs([wid], timeout_s=150))[wid]
    print("before:", clean["graph"]["verified"], clean["evidence"]["status"])
    assert clean["verified"], f"a clean run must verify: {verification_problem(wid, clean)}"

    asyncio.run(tamper(wid, "advance#1"))
    after = asyncio.run(verify_runs([wid], timeout_s=0))[wid]
    problem = verification_problem(wid, after)
    print("after: ", after["graph"]["verified"], after["evidence"]["status"], "-", problem)
    assert after["graph"]["verified"], "the graph history was not touched - it must still verify"
    assert after["evidence"]["status"] == "mismatch" and not after["verified"]
    assert "advance#1" in problem
    print("ok - E6 rejects a run whose sealed record changed while its graph history is intact")
    return 0


if __name__ == "__main__":
    sys.exit(main())
