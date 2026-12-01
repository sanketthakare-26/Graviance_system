from app.services import tracing


def test_tracing_is_off_in_tests_and_a_safe_no_op():
    assert tracing.get_client() is None
    with tracing.trace_root("x", trace_id="0" * 32) as root:
        with tracing.observe("child", as_type="agent") as obs:
            obs.update(output={"ok": True})  # must not raise
        root.update(output={"ok": True})
    assert tracing.trace_url("abc") is None


def test_mask_hook_removes_pii_from_everything_sent():
    data = {"input": "call 9876543210 or mail a.b@gmail.com", "nested": [{"t": "My name is Ramesh Patil"}], "n": 3}
    masked = tracing._mask(data=data)
    flat = str(masked)
    assert "9876543210" not in flat and "gmail" not in flat and "Ramesh" not in flat
    assert masked["n"] == 3


def test_every_observation_is_marked_public_when_enabled(monkeypatch):
    """Regression: marking only the root made traces public for seconds, then private again
    (child spans re-send trace attributes). Every span must carry the public flag."""
    from contextlib import contextmanager

    from app.config import settings

    marked = []

    class Span:
        def __init__(self, name):
            self.name = name

        def set_trace_as_public(self):
            marked.append(self.name)

        def update(self, **_):
            pass

    class Client:
        @contextmanager
        def _cm(self, name):
            yield Span(name)

        def start_as_current_observation(self, **kw):
            return self._cm(kw["name"])

    monkeypatch.setattr(tracing, "get_client", lambda: Client())
    monkeypatch.setattr(settings, "langfuse_public_traces", True)
    with tracing.trace_root("root", trace_id="3" * 32):
        with tracing.observe("child"):
            with tracing.observe("grandchild"):
                pass
    assert marked == ["root", "child", "grandchild"]

    marked.clear()
    monkeypatch.setattr(settings, "langfuse_public_traces", False)
    with tracing.observe("private"):
        pass
    assert marked == []


def test_tracing_failure_never_breaks_the_app(monkeypatch):
    class Broken:
        def start_as_current_observation(self, **_):
            raise RuntimeError("langfuse down")

    monkeypatch.setattr(tracing, "get_client", lambda: Broken())
    with tracing.observe("x", trace_id="1" * 32) as obs:
        obs.update(output=1)
    ran = []
    with tracing.trace_root("y", trace_id="2" * 32):
        ran.append(True)
    assert ran == [True]
