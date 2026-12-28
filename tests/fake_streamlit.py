"""A minimal stand-in for streamlit so the About pages can be executed in tests without a browser."""
import sys
import types


class Ctx:
    def __init__(self, rec): self._rec = rec
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def __getattr__(self, n): return getattr(self._rec, n)


class Rec:
    def __init__(self, pick=None):
        self.pick, self.session_state, self.html, self.calls = pick or {}, {}, [], []
        self.query_params = {}

    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return lambda *a, **k: self.calls.append(n)

    def cache_data(self, *a, **k):
        return a[0] if a and callable(a[0]) else (lambda f: f)

    def columns(self, spec, **k):
        return [Ctx(self) for _ in range(spec if isinstance(spec, int) else len(spec))]

    def tabs(self, names): return [Ctx(self) for _ in names]
    def container(self, *a, **k): return Ctx(self)
    def status(self, *a, **k): return Ctx(self)
    def popover(self, *a, **k): return Ctx(self)
    @property
    def sidebar(self): return Ctx(self)
    def _state(self, key, default=None): return self.session_state.get(key, default) if key else default
    def multiselect(self, label, options, default=None, key=None, **k): return self._state(key, default or [])
    def date_input(self, label, value=None, key=None, **k): return self._state(key, value)
    def text_input(self, label, value="", key=None, **k): return self._state(key, value)
    def number_input(self, label, *a, key=None, **k): return self._state(key, 0)
    def file_uploader(self, *a, **k): return None
    def rerun(self): self.calls.append("rerun")
    def expander(self, *a, **k): return Ctx(self)

    def radio(self, label, options, key=None, format_func=None, **k):
        if format_func:
            for o in options: format_func(o)
        v = self.pick.get(key); return v if v in list(options) else list(options)[0]

    def selectbox(self, label, options, key=None, **k):
        v = self.pick.get(key); return v if v in list(options) else list(options)[0]

    def slider(self, label, mn, mx, value=None, key=None, **k): return self._state(key, value if value is not None else mn)
    def checkbox(self, label, value=False, key=None, **k): return self.pick.get(key, value)
    def button(self, label, key=None, **k): return self.pick.get(key, False)
    def markdown(self, h, **k): self.html.append(("md", h))


def install(pick=None):
    """Put a fake streamlit (and, if altair is missing, a fake altair) into sys.modules."""
    st = Rec(pick)
    m = types.ModuleType("streamlit")
    m.__getattr__ = lambda n: getattr(st, n)
    m.session_state = st.session_state
    comp, v1 = types.ModuleType("streamlit.components"), types.ModuleType("streamlit.components.v1")
    v1.html = lambda h, height=0, scrolling=False: st.html.append(("component", h, height))
    comp.v1, m.components = v1, comp
    sys.modules.update({"streamlit": m, "streamlit.components": comp, "streamlit.components.v1": v1})
    try:
        import altair  # noqa: F401
        altair.Chart
    except Exception:
        class Any:
            def __getattr__(self, n): return Any()
            def __call__(self, *a, **k): return Any()
            def __add__(self, o): return Any()
            def __gt__(self, o): return Any()
        alt = types.ModuleType("altair"); alt.__getattr__ = lambda n: Any(); sys.modules["altair"] = alt
    return st
