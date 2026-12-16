"""A wall-clock budget for one serverless call (Vercel Hobby kills a function at 60 s)."""
import time


class OutOfTime(Exception):
    """Raised when a step cannot start because the call's time is nearly used up. Never a failure of the data."""


class Budget:
    def __init__(self, seconds):
        self.end = time.monotonic() + seconds

    def left(self):
        return self.end - time.monotonic()
