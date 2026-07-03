"""
Run controller — lets the UI pause / resume / step / stop the loop BETWEEN
iterations. Single active run at a time (local thesis app), so one global
controller is enough.

Pipeline calls gate() before starting each iteration:
  - if stopped  -> raises Stopped (loop ends cleanly)
  - if paused   -> blocks until resumed
Step mode auto-pauses after every iteration.
"""
import threading


class Stopped(Exception):
    pass


class Controller:
    def __init__(self):
        self._resume = threading.Event()
        self._resume.set()
        self._stopped = False
        self.step = False

    def reset(self, step=False):
        self._resume.set()
        self._stopped = False
        self.step = step

    # --- UI actions ---
    def pause(self):
        self._resume.clear()

    def resume(self):
        self._resume.set()

    def set_step(self, on: bool):
        self.step = on
        if on:
            # next gate will block after the current iteration finishes
            pass

    def stop(self):
        self._stopped = True
        self._resume.set()   # unblock any wait so the loop can exit

    # --- pipeline side ---
    @property
    def paused(self):
        return not self._resume.is_set()

    def gate(self):
        if self._stopped:
            raise Stopped()
        self._resume.wait()
        if self._stopped:
            raise Stopped()

    def after_iter(self):
        """In step mode, pause automatically after each iteration."""
        if self.step:
            self._resume.clear()


CTRL = Controller()
