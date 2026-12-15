import signal
import subprocess

import pytest

from research import supervisor


def test_pauses_only_isolated_worker_and_resumes(monkeypatch):
    sources = iter([True, False, False, True])
    monkeypatch.setattr(supervisor.storage, "ac_power", lambda: next(sources))
    calls = []
    monkeypatch.setattr(supervisor.os, "killpg", lambda pid, sig: calls.append((pid, sig)))

    class Child:
        pid = 123
        done = False
        tick = 0

        def poll(self):
            return 0 if self.done else None

        def wait(self, timeout=None):
            self.tick += 1
            if self.tick < 4:
                raise subprocess.TimeoutExpired("demo", timeout)
            self.done = True
            return 0

    assert supervisor.watch(Child()) == 0
    assert calls == [(123, signal.SIGSTOP), (123, signal.SIGCONT)]


def test_cancellation_does_not_strand_paused_worker(monkeypatch):
    monkeypatch.setattr(supervisor.storage, "ac_power", lambda: False)
    calls = []
    monkeypatch.setattr(supervisor.os, "killpg", lambda pid, sig: calls.append((pid, sig)))

    class Child:
        pid = 123

        def poll(self):
            return None

        def wait(self, timeout=None):
            if timeout:
                raise KeyboardInterrupt
            return 130

    with pytest.raises(KeyboardInterrupt):
        supervisor.watch(Child())
    assert calls == [(123, signal.SIGSTOP), (123, signal.SIGCONT), (123, signal.SIGINT)]


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP])
def test_termination_and_terminal_close_cleanup_worker_group(monkeypatch, sig):
    calls = []
    original = signal.getsignal(sig)
    monkeypatch.setattr(supervisor.storage, "ac_power", lambda: False)
    monkeypatch.setattr(supervisor.os, "killpg", lambda pid, s: calls.append((pid, s)))

    class Child:
        pid = 123

        def poll(self):
            return None

        def wait(self, timeout=None):
            if timeout:
                handler = signal.getsignal(sig)
                assert callable(handler)
                handler(sig, None)
            return 130

    with pytest.raises(SystemExit) as ex:
        supervisor.watch(Child())
    assert ex.value.code == 128 + sig
    assert calls == [(123, signal.SIGSTOP), (123, signal.SIGCONT), (123, signal.SIGINT)]
    assert signal.getsignal(sig) == original
