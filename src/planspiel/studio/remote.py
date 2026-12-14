"""The remote side of stopping an execution (F6, 0.5.4): what the runner submitted to Gleitzeit, and whether
each of those runs is confirmed ended.

Stopping the local runner never proves that its Gleitzeit runs ended. After a time limit the supervisor
asks Gleitzeit about every run the runner submitted (submissions.jsonl), cancels each that is still going,
and asks again until it is confirmed ended. Four kinds are kept apart:
    confirmed      the run is in a final state (it had ended, or it was cancelled and that is confirmed)
    unresolved     a known run whose end could not be confirmed (Gleitzeit unreachable, no final state in time)
    outcome unknown a submission noted as being sent with no run id recorded - Gleitzeit may or may not have
                   created a run (with Gleitzeit 0.5.8 a timed-out submission may even have created two)
A confirmed cancellation means Gleitzeit stopped the run; it does not mean that a model call already under
way inside it was interrupted."""
import asyncio
import json
import time
from typing import Callable, Dict, List

FINAL = {"completed", "completed_with_warnings", "completed_with_skips", "failed", "cancelled", "timeout"}


def submissions(path: str) -> Dict:
    """{"known": [run ids], "unknown": [seq ...]} from the runner's submission record."""
    ids, sent = {}, []
    try:
        with open(path) as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue                       # a line cut by a kill: its submission is unknown below
                if e.get("event") == "submitting":
                    sent.append(e["seq"])
                elif e.get("event") == "submitted":
                    ids[e["seq"]] = e["workflow_id"]
    except FileNotFoundError:
        pass
    return {"known": [ids[s] for s in sorted(ids)], "unknown": [s for s in sent if s not in ids]}


class Gleitzeit:
    """Status and cancel through Gleitzeit's client, at the execution's address."""

    def __init__(self, api: str):
        self.api = api

    async def _with(self, fn):
        from gleitzeit.client import GleitzeitClient
        async with GleitzeitClient(self.api) as c:
            return await fn(c)

    def status(self, wid: str) -> str:
        return asyncio.run(self._with(lambda c: c.get_workflow_status(wid))).status

    def cancel(self, wid: str) -> None:
        asyncio.run(self._with(lambda c: c.cancel_workflow(wid)))


def resolve(known: List[str], remote, settle_s: float = 30.0, every_s: float = 1.0,
            sleep: Callable[[float], None] = time.sleep) -> Dict:
    """Every known run confirmed ended (cancelled if it was still going), or unresolved - with the reason."""
    confirmed, cancelled, unresolved = {}, [], {}
    for wid in known:
        try:
            st = remote.status(wid)
        except Exception as exc:                   # noqa: BLE001 - any failure: not confirmed
            unresolved[wid] = f"status not readable: {type(exc).__name__}: {exc}"[:300]
            continue
        if st in FINAL:
            confirmed[wid] = st                    # ended already: nothing to cancel
            continue
        try:
            remote.cancel(wid)
        except Exception as exc:                   # noqa: BLE001
            # a 409 "already finished" race: ask again below rather than trust the error
            unresolved[wid] = f"cancel failed: {type(exc).__name__}: {exc}"[:300]
        deadline = time.monotonic() + settle_s
        while True:
            try:
                st = remote.status(wid)
            except Exception as exc:               # noqa: BLE001
                unresolved[wid] = f"status not readable after cancel: {type(exc).__name__}: {exc}"[:300]
                break
            if st in FINAL:
                confirmed[wid] = st
                unresolved.pop(wid, None)
                if st == "cancelled":
                    cancelled.append(wid)
                break
            if time.monotonic() >= deadline:
                unresolved[wid] = f"still {st} {settle_s:.0f} s after the cancel"
                break
            sleep(every_s)
    return {"confirmed": confirmed, "cancelled": cancelled, "unresolved": unresolved}


def summary(remote_state: Dict, unknown: List) -> Dict:
    """The honest sentence about the remote side - 'stopped' only when nothing is open."""
    confirmed, unresolved = remote_state["confirmed"], remote_state["unresolved"]
    open_items = bool(unresolved or unknown)
    parts = [f"{len(confirmed)} Gleitzeit run{'s' if len(confirmed) != 1 else ''} confirmed ended"
             f" ({len(remote_state['cancelled'])} cancelled now)"]
    if unresolved:
        parts.append(f"{len(unresolved)} not confirmed ended - check Gleitzeit")
    if unknown:
        parts.append(f"{len(unknown)} submission{'s' if len(unknown) != 1 else ''} with an unknown outcome (sent, no run "
                     "id recorded) - check Gleitzeit before starting again")
    return {"fully_stopped": not open_items, "text": "; ".join(parts),
            "note": "a confirmed cancellation means Gleitzeit stopped the run; a model call already under way in it "
                    "may still have completed"}
