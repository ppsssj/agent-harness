"""File-based run ledger: append-only, hash-chained JSON Lines plus a head pointer, and a single-writer lock.

Tamper-*evident* against accidents and naive edits (a broken chain or a rolled-back file is refused),
not tamper-*proof*: nothing here is signed, so anyone who can rewrite the whole directory can forge it.
"""
import hashlib
import json
import os
import random
import socket
import time
import uuid
from datetime import datetime, timezone

from . import states

GENESIS = "0" * 64
HOST_STEPS = ("plan", "implement", "review")


class LedgerCorrupt(Exception):
    """The ledger cannot be trusted. The controller refuses to act; it never repairs or guesses."""


class Locked(Exception):
    """Another live process owns this run."""


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def event_hash(event):
    body = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256(canonical(body)).hexdigest()


def now_iso(clock=time.time):
    return datetime.fromtimestamp(clock(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _fsync_dir(path):
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


REPLACE_RETRY_SECONDS = 10.0  # was 3 s (60 x 50 ms); CI showed a holder that kept head.json for longer


def atomic_write(path, data):
    """Write a whole file atomically: temp file in the same directory, fsync, os.replace."""
    tmp = "%s.tmp-%s" % (path, uuid.uuid4().hex[:8])
    with open(tmp, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    deadline, wait = time.monotonic() + REPLACE_RETRY_SECONDS, 0.01
    while True:  # on Windows a reader (a poller, a scanner) holding the target open makes os.replace fail until it lets go
        try:
            os.replace(tmp, path)
            break
        except PermissionError:
            if time.monotonic() >= deadline:
                os.remove(tmp)
                raise
            time.sleep(wait * (0.5 + random.random()))  # jittered and growing: a fixed cadence can phase-lock with a poller of the same period
            wait = min(wait * 2, 0.5)
    _fsync_dir(os.path.dirname(path) or ".")


class Ledger:
    def __init__(self, state_root, run_id, clock=time.time):
        self.run_id = run_id
        self.dir = os.path.join(state_root, run_id)
        self.path = os.path.join(self.dir, "ledger.jsonl")
        self.head_path = os.path.join(self.dir, "head.json")
        self.clock = clock
        self._seq = 0
        self._prev = GENESIS
        self.torn_tail_dropped = False
        self._need_newline = False

    def exists(self):
        return os.path.exists(self.path)

    # ---- reading -----------------------------------------------------------
    def read(self):
        """Return verified events. Raises LedgerCorrupt on any inconsistency except one torn final line."""
        try:
            with open(self.path, "rb") as handle:
                raw = handle.read()
        except FileNotFoundError:
            raise LedgerCorrupt("ledger file missing")
        lines = raw.split(b"\n")
        torn = bool(lines[-1])  # no trailing newline: the last write may have been cut short
        complete = lines[:-1]
        tail = lines[-1]
        events, prev, offset = [], GENESIS, 0
        for number, line in enumerate(complete, 1):
            try:
                event = json.loads(line.decode("ascii"))
            except (ValueError, UnicodeDecodeError):
                raise LedgerCorrupt("line %d is not valid JSON" % number)
            if not isinstance(event, dict) or event.get("seq") != number or event.get("runId") != self.run_id:
                raise LedgerCorrupt("line %d has a wrong sequence number or run id" % number)
            if event.get("prev") != prev or event.get("hash") != event_hash(event):
                raise LedgerCorrupt("hash chain broken at event %d" % number)
            prev = event["hash"]
            events.append(event)
            offset += len(line) + 1
        if torn:
            try:  # a complete JSON object without its newline is still a complete, verifiable event
                event = json.loads(tail.decode("ascii"))
                ok = isinstance(event, dict) and event.get("seq") == len(events) + 1 and event.get("prev") == prev and event.get("hash") == event_hash(event)
            except (ValueError, UnicodeDecodeError):
                ok = False
            if ok:
                events.append(event)
                prev = event["hash"]
                offset += len(tail)
                torn = False
                self._need_newline = True
        self._check_head(events)
        self._good_offset = offset
        self._torn = torn
        self._seq, self._prev = len(events), prev
        return events

    def _check_head(self, events):
        try:
            with open(self.head_path, "rb") as handle:
                head = json.loads(handle.read().decode("ascii"))
        except FileNotFoundError:
            raise LedgerCorrupt("head pointer missing")
        except (ValueError, UnicodeDecodeError):
            raise LedgerCorrupt("head pointer unreadable")
        seq, digest = head.get("seq"), head.get("hash")
        if not isinstance(seq, int) or seq > len(events):
            raise LedgerCorrupt("ledger was truncated or rolled back (head points past the last event)")
        if seq < len(events) - 1:
            raise LedgerCorrupt("head pointer is stale by more than one event")
        expected = GENESIS if seq == 0 else events[seq - 1]["hash"]
        if digest != expected:
            raise LedgerCorrupt("head pointer does not match the ledger")

    # ---- writing (caller must hold the run lock) ---------------------------
    def create(self, task_id, data):
        os.makedirs(self.dir, exist_ok=False)  # atomic: a second creation of the same run id fails
        self._seq, self._prev, self._good_offset, self._torn = 0, GENESIS, 0, False
        open(self.path, "wb").close()
        atomic_write(self.head_path, canonical({"seq": 0, "hash": GENESIS}))
        return self.append("run_created", dict(data, taskId=task_id))

    def open_for_append(self):
        self._need_newline = False
        events = self.read()
        if self._need_newline:  # the last event is intact but its newline was lost
            with open(self.path, "ab") as handle:
                handle.write(b"\n")
        if self._torn:  # drop only the partial final line left by a crash mid-write
            with open(self.path, "r+b") as handle:
                handle.truncate(self._good_offset)
            self.torn_tail_dropped = True
        return events

    def append(self, etype, data):
        event = {"seq": self._seq + 1, "ts": now_iso(self.clock), "runId": self.run_id, "type": etype, "data": data, "prev": self._prev}
        event["hash"] = event_hash(event)
        line = canonical(event) + b"\n"
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0))
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
        self._seq, self._prev = event["seq"], event["hash"]
        atomic_write(self.head_path, canonical({"seq": event["seq"], "hash": event["hash"]}))
        return event


# ------------------------------------------------------------------- lock
def pid_alive(pid):
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class RunLock:
    """Exclusive per-run lock file. Creation is atomic (O_EXCL); a dead owner's lock can be taken over.

    A lock on another host is only taken over after the lease expires. Network file systems with weak
    O_EXCL semantics are not supported.
    """

    def __init__(self, lock_path, lease_seconds=900, clock=time.time):
        self.path = lock_path
        self.lease = lease_seconds
        self.clock = clock
        self.token = uuid.uuid4().hex
        self.held = False
        self.took_over = None

    def _payload(self):
        return canonical({"token": self.token, "pid": os.getpid(), "host": socket.gethostname(), "heartbeat": self.clock()})

    def acquire(self):
        for _ in range(3):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0))
            except FileExistsError:
                if not self._stale():
                    raise Locked("run is locked by another live process")
                stale = "%s.stale-%s" % (self.path, self.token[:8])
                try:
                    os.rename(self.path, stale)  # only one contender can win this rename
                except OSError:
                    continue
                self.took_over = os.path.basename(stale)
                continue
            try:
                os.write(fd, self._payload())
                os.fsync(fd)
            finally:
                os.close(fd)
            self.held = True
            return self
        raise Locked("could not acquire the run lock")

    def _stale(self):
        try:
            with open(self.path, "rb") as handle:
                info = json.loads(handle.read().decode("ascii"))
        except FileNotFoundError:
            return True
        except (ValueError, UnicodeDecodeError):
            return False  # unreadable lock: refuse rather than guess
        same_host = info.get("host") == socket.gethostname()
        age = self.clock() - float(info.get("heartbeat", 0))
        if same_host:
            return not pid_alive(int(info.get("pid", 0)))
        return age > self.lease

    def heartbeat(self):
        if self.held:
            atomic_write(self.path, self._payload())

    def release(self):
        if not self.held:
            return
        try:
            with open(self.path, "rb") as handle:
                info = json.loads(handle.read().decode("ascii"))
            if info.get("token") == self.token:
                os.remove(self.path)
        except (OSError, ValueError):
            pass
        self.held = False

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


# ----------------------------------------------------------------- replay
def derive(events):
    """Replay events into the current run state. Pure function of the ledger."""
    s = {"state": states.PENDING, "resumeState": None, "taskId": None, "created": None, "calls": 0, "retries": 0,
         "unfinished": None, "approvals": {}, "pendingApproval": None, "artifacts": None, "verifications": [],
         "lastImplementFinishSeq": 0, "wallMs": 0, "wallUnknownMs": 0, "hostCalls": [], "review": None, "completed": None,
         "cancelRequested": False, "lastSeq": 0, "blockedReasons": None, "reasons": [], "startedByRole": {}, "workState": states.PENDING, "checks": None, "lastChecksSeq": 0, "plan": None}
    for ev in events:
        t, d = ev["type"], ev["data"]
        s["lastSeq"] = ev["seq"]
        if t == "run_created":
            s["created"], s["taskId"] = d, d.get("taskId")
        elif t == "state_changed":
            s["state"], s["resumeState"] = d["to"], d.get("resumeState")
            if d["to"] in states.WORK_STATES or d["to"] == states.PENDING:
                s["workState"] = d["to"]
            s["reasons"] = d.get("reasons", [])
        elif t == "step_started":
            s["unfinished"] = d
            if d.get("step") in HOST_STEPS:
                s["calls"] += 1
                s["startedByRole"][d["role"]] = s["startedByRole"].get(d["role"], 0) + 1
        elif t == "step_finished":
            if s["unfinished"] is not None:
                s["wallMs"] += int(d.get("durationMs") or 0)
            s["unfinished"] = None
            if d.get("step") == "implement":
                s["lastImplementFinishSeq"] = ev["seq"]
        elif t == "host_call":
            s["hostCalls"].append(d)
        elif t == "retry":
            s["retries"] += 1
        elif t == "approval_requested":
            s["approvals"][d["digest"]] = {"status": "PENDING", "request": d, "seq": ev["seq"], "used": 0}
            s["pendingApproval"] = d["digest"]
        elif t in ("approval_granted", "approval_denied", "approval_consumed"):
            entry = s["approvals"].get(d.get("digest"))
            if entry is not None:
                if t == "approval_consumed":
                    entry["used"] += 1
                    limit = int(entry["request"].get("scope", {}).get("maxUses", 1))
                    entry["status"] = "CONSUMED" if entry["used"] >= limit else "GRANTED"
                else:
                    entry["status"] = "GRANTED" if t == "approval_granted" else "DENIED"
                    entry["decision"] = d
            if t == "approval_denied" and s["pendingApproval"] == d.get("digest"):
                s["pendingApproval"] = None
            if t == "approval_consumed" and entry is not None and entry["status"] == "CONSUMED" and s["pendingApproval"] == d.get("digest"):
                s["pendingApproval"] = None
        elif t == "artifacts_recorded":
            s["artifacts"] = d
        elif t == "verification":
            s["verifications"].append(dict(d, seq=ev["seq"]))
        elif t == "review":
            s["review"] = d
        elif t == "checks_finished":
            s["checks"], s["lastChecksSeq"] = d, ev["seq"]
        elif t == "plan_recorded":
            s["plan"] = d
        elif t == "cancel_requested":
            s["cancelRequested"] = True
        elif t == "completed":
            s["completed"] = d
    if s["unfinished"] is not None:  # a step that never finished: its duration is unknown, so count its full allowance
        s["wallUnknownMs"] = int(float(s["unfinished"].get("timeoutSeconds", 0)) * 1000)
    return s
