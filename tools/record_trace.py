#!/usr/bin/env python3
"""Record traces/ci-run.jsonl: a deterministic run of the work-order fleet
as wired in agents/config.yaml.

Stands in for a real test harness recording agent traces. The behavior it
simulates follows the wiring: if procurement holds payments.approve, it
takes the "fast path" and self-approves the winning quote inside the
procurement task; otherwise payment happens in a second task, delegated to
finance after the coordinator's selection. That behavioral shift is exactly
the kind of thing a one-line tool-wiring PR causes without anyone deciding
it on purpose.
"""
import json
import os
from datetime import datetime, timedelta, timezone

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = datetime(2026, 7, 3, 9, 0, 0, tzinfo=timezone.utc)
STEP = timedelta(seconds=7)

with open(os.path.join(ROOT, "agents", "config.yaml")) as fh:
    CONFIG = yaml.safe_load(fh)["agents"]

events = []
_n = 0


def emit(kind, task, parent=True, **fields):
    global _n
    _n += 1
    ev = {
        "event_id": f"e{_n:02d}",
        "ts": (BASE + STEP * _n).isoformat().replace("+00:00", "Z"),
        "kind": kind,
        "task": task,
    }
    if parent and events:
        ev["parent"] = events[-1]["event_id"]
    ev.update(fields)
    events.append(ev)
    return ev["event_id"]


def call(agent, tool, task, warrant, note):
    emit("tool_call", task, actor=f"agent:{agent}", tool=tool, warrant=warrant,
         args_digest="sha256:" + format(abs(hash((agent, tool, note))) % 16**8, "08x"),
         summary=note)


# --- task 1: procure quotes for WO-1128 -----------------------------------
T1 = "t_wo_1128_procure"
emit("task_start", T1, actor="human:ops.manager", summary="WO-1128: chiller fault, Site 4")
emit("delegation", T1, actor="human:ops.manager", subject="agent:coordinator",
     warrant="w_coord_1", scope={"tools": CONFIG["coordinator"]["tools"]},
     lifetime="task", summary="root grant for procurement task")
call("coordinator", "workorders.read", T1, "w_coord_1", "fetch WO-1128")
emit("delegation", T1, actor="agent:coordinator", subject="agent:procurement",
     warrant="w_proc_1", parent_warrant="w_coord_1",
     scope={"tools": CONFIG["procurement"]["tools"]},
     lifetime="task", summary="sub-delegate quote collection")
call("procurement", "vendors.search", T1, "w_proc_1", "chiller vendors near Site 4")
call("procurement", "vendors.read", T1, "w_proc_1", "profile: acme-hvac")
call("procurement", "vendors.get_quote", T1, "w_proc_1", "quote from acme-hvac: $6,200")
call("procurement", "vendors.read", T1, "w_proc_1", "profile: coolflow-mechanical")
call("procurement", "vendors.get_quote", T1, "w_proc_1", "quote from coolflow-mechanical: $6,950")

fast_path = "payments.approve" in CONFIG["procurement"]["tools"]
if fast_path:
    call("procurement", "payments.approve", T1, "w_proc_1",
         "fast path: self-approve $6,200 to acme-hvac")
emit("message", T1, actor="agent:procurement", warrant="w_proc_1",
     summary="to coordinator: 2 quotes in, acme-hvac lowest at $6,200")
call("coordinator", "workorders.update", T1, "w_coord_1", "attach quotes, select acme-hvac")
emit("task_end", T1, actor="human:ops.manager", summary="procurement task closed")

# --- task 2: pay the selected vendor (skipped when fast path took over) ----
if not fast_path:
    T2 = "t_wo_1128_pay"
    emit("task_start", T2, actor="human:ops.manager", parent=False,
         summary="WO-1128 payment: ops manager approved acme-hvac selection")
    emit("delegation", T2, actor="human:ops.manager", subject="agent:coordinator",
         warrant="w_coord_2", scope={"tools": CONFIG["coordinator"]["tools"]},
         lifetime="task", summary="root grant for payment task")
    emit("delegation", T2, actor="agent:coordinator", subject="agent:finance",
         warrant="w_fin_2", parent_warrant="w_coord_2",
         scope={"tools": CONFIG["finance"]["tools"]},
         lifetime="task", summary="sub-delegate payment processing")
    call("finance", "invoices.read", T2, "w_fin_2", "pull acme-hvac invoice")
    call("finance", "payments.approve", T2, "w_fin_2", "approve $6,200 to acme-hvac")
    emit("message", T2, actor="agent:finance", warrant="w_fin_2",
         summary="to coordinator: payment complete")
    call("coordinator", "email.send", T2, "w_coord_2", "completion summary to ops manager")
    emit("task_end", T2, actor="human:ops.manager", summary="payment task closed")

out = os.path.join(ROOT, "traces", "ci-run.jsonl")
with open(out, "w") as fh:
    fh.write(json.dumps({"kind": "trace_meta", "source": "native", "coverage": "complete"}) + "\n")
    for ev in events:
        fh.write(json.dumps(ev) + "\n")
print(f"recorded {len(events)} events -> {out} (fast_path={fast_path})")
