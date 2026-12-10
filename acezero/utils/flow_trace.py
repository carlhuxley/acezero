# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""CallRecorder: which ACE class calls which method on another, recorded
from a real run with sys.setprofile.

Glue for features/flow_diagram.feature (hand-written: ACE's import filter
blocks sys). generate_flow_doc.py records a stubbed build with it and
renders the events with acezero/utils/flow_diagram.py.
"""

import sys


class CallRecorder:
    """Records {"caller", "callee", "method"} for each call whose frame's
    self (or cls) is an instance of a class defined in an acezero.* module, or of
    a stand-in named in `aliases`; caller is the nearest calling frame whose
    self is such a class. Restores the previous profile function on exit."""

    def __init__(self, aliases=None):
        """`aliases` maps a class to the name to record it, and any subclass
        of it, under."""
        self._aliases = dict(aliases or {})
        self.events = []
        self._previous = None

    def __enter__(self):
        """Start recording: install the recorder as the profile function."""
        self._previous = sys.getprofile()
        sys.setprofile(self._profile)
        return self

    def __exit__(self, *exc_info):
        """Stop recording; an exception from the block still propagates."""
        sys.setprofile(self._previous)
        return False

    def _profile(self, frame, event, _arg):
        if event != "call":
            return
        callee = self._class_name(frame)
        if callee is None:
            return
        caller = None
        parent = frame.f_back
        while parent is not None:
            caller = self._class_name(parent)
            if caller is not None:
                break
            parent = parent.f_back
        if caller is None:
            return
        self.events.append({"caller": caller, "callee": callee, "method": frame.f_code.co_name})

    def _class_name(self, frame):
        code = frame.f_code
        if code.co_argcount == 0:
            return None
        first = code.co_varnames[0]
        if first not in ("self", "cls"):
            return None
        owner = frame.f_locals.get(first)
        cls = owner if isinstance(owner, type) else type(owner)
        if not _defines(cls, code):
            # e.g. dataclass(cls) or an enum's value property: a function
            # that is handed the class, not one of its methods.
            return None
        for alias_cls, name in self._aliases.items():
            if issubclass(cls, alias_cls):
                return name
        if cls.__module__.split(".")[0] == "acezero":
            return cls.__name__
        return None


def _defines(cls, code):
    """Whether `code` is the body of a method found on cls's MRO."""
    for klass in cls.__mro__:
        attr = vars(klass).get(code.co_name)
        if attr is None:
            continue
        func = getattr(attr, "__func__", attr)
        return getattr(func, "__code__", None) is code
    return False
