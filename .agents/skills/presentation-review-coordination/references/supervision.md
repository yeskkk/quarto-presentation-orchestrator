# Detailed supervision

Prefer this order:

1. read the latest log and checkpoint;
2. inspect durable source/evidence modification times and sizes;
3. determine whether progress is healthy, silent but durable, misdirected, blocked, or stalled;
4. steer with one concrete next action;
5. restart only when the current agent is unresponsive, repeatedly violating boundaries, or unable to recover;
6. restart from the last checkpoint and record the decision in UTC.

The main planner normally waits twenty minutes or a delivery event. Do not create noise by flagging inactive or not-yet-assigned presentations.


Use `qpres supervise <slug> --coordinator --presentation <id> --record` to capture per-role health. Start the review coordinator before lesson authors so routine supervision exists while the planner is waiting.
