"""AH-11: the atomic write of ledger pointers must survive a reader that keeps the target open for longer than a few milliseconds (Windows refuses os.replace then)."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah04"))
import sandbox as sb  # noqa: E402,F401  (puts the tools directory, or the mutated copy, on the path)
from agent_harness.workflow import ledger  # noqa: E402


class AtomicWriteTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="aw-")
        self.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))
        self.path = os.path.join(self.dir, "head.json")
        ledger.atomic_write(self.path, b"old")

    def hold(self, seconds):
        """A reader that keeps the file open (as a scanner or a slow poller can)."""
        ready = threading.Event()

        def run():
            with open(self.path, "rb") as handle:
                handle.read()
                ready.set()
                time.sleep(seconds)
        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(ready.wait(5))
        self.addCleanup(thread.join)

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to replace a file another handle has open")
    def test_a_holder_longer_than_the_old_three_second_window_does_not_fail_the_write(self):
        self.hold(4.0)
        started = time.monotonic()
        ledger.atomic_write(self.path, b"new")  # the earlier fixed 60 x 50 ms loop gave up after 3 s here
        self.assertGreaterEqual(time.monotonic() - started, 3.0)
        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), b"new")

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to replace a file another handle has open")
    def test_a_holder_that_never_lets_go_fails_after_the_bounded_window_and_leaves_no_temp_file(self):
        original = ledger.REPLACE_RETRY_SECONDS
        ledger.REPLACE_RETRY_SECONDS = 0.4
        self.addCleanup(setattr, ledger, "REPLACE_RETRY_SECONDS", original)
        self.hold(1.5)
        with self.assertRaises(PermissionError):
            ledger.atomic_write(self.path, b"new")
        self.assertEqual([n for n in os.listdir(self.dir) if ".tmp-" in n], [])

    def test_retry_waits_are_jittered_and_grow_so_they_cannot_phase_lock_with_a_poller(self):
        waits, calls = [], []
        real_replace, real_sleep = os.replace, time.sleep

        def refusing(a, b):
            calls.append(1)
            if len(calls) <= 6:
                raise PermissionError(13, "denied")
            return real_replace(a, b)
        os.replace = refusing
        time.sleep = lambda s: waits.append(s)
        try:
            ledger.atomic_write(self.path, b"new")
        finally:
            os.replace, time.sleep = real_replace, real_sleep
        self.assertEqual(len(waits), 6)
        self.assertGreater(len(set(round(w, 6) for w in waits)), 3)  # not a constant cadence
        self.assertGreater(max(waits), 2 * min(waits))  # and growing


if __name__ == "__main__":
    unittest.main()
