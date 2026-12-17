"""Unit tests for POSIX advisory file locking used by Cron commands."""
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from apps.core.locking import CronLock


class CronLockTests(SimpleTestCase):
    def test_prevents_concurrent_lock_and_releases_cleanly(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            lock_dir = Path(tmpdir)

            with CronLock("check_websites", lock_dir=lock_dir) as first_lock:
                self.assertTrue(first_lock.acquired)

                with CronLock("check_websites", lock_dir=lock_dir) as second_lock:
                    self.assertFalse(second_lock.acquired)

            # After exiting the first lock, a subsequent lock must succeed
            with CronLock("check_websites", lock_dir=lock_dir) as third_lock:
                self.assertTrue(third_lock.acquired)
