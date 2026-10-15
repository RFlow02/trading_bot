"""dict/list subclasses that report mutations to their owner (G2 operational indexes).

They read, iterate and compare exactly like the built-in containers. Every
mutation made through Python container methods notifies the owner, so indexes
and change tracking cannot silently diverge from the authoritative content.
Copies and pickles are plain built-in containers without an owner.
A deliberate C-level bypass (dict.__setitem__(d, ...)) is not observable; owners
treat an unexpected container object as "index unusable" and fall back to scans.
"""


class ObservedDict(dict):
    __slots__ = ("_on_change",)

    def __init__(self, on_change=None):
        super().__init__()
        self._on_change = on_change

    def _changed(self, key):
        if self._on_change is not None:
            self._on_change(key)

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self._changed(key)

    def __delitem__(self, key):
        super().__delitem__(key)
        self._changed(key)

    def pop(self, key, *default):
        present = key in self
        value = super().pop(key, *default)
        if present:
            self._changed(key)
        return value

    def popitem(self):
        key, value = super().popitem()
        self._changed(key)
        return key, value

    def setdefault(self, key, default=None):
        if key in self:
            return self[key]
        self[key] = default
        return default

    def update(self, *args, **kwargs):
        for key, value in dict(*args, **kwargs).items():
            self[key] = value

    def __ior__(self, other):
        self.update(other)
        return self

    def clear(self):
        keys = list(self)
        super().clear()
        for key in keys:
            self._changed(key)

    def __reduce_ex__(self, protocol):
        return dict, (dict(self),)

    def __reduce__(self):
        return dict, (dict(self),)


class ObservedList(list):
    """Append-only by contract: any other mutation reports to the owner.

    With allow_append=False (default) appends are reported too, because a
    direct append bypasses the owner's validation and index maintenance.
    """

    __slots__ = ("_on_mutation", "_allow_append")

    def __init__(self, on_mutation=None, *, allow_append=False):
        super().__init__()
        self._on_mutation = on_mutation
        self._allow_append = allow_append

    def _mutated(self):
        if self._on_mutation is not None:
            self._on_mutation()

    def append(self, item):
        super().append(item)
        if not self._allow_append:
            self._mutated()

    def extend(self, items):
        super().extend(items)
        if not self._allow_append:
            self._mutated()

    def insert(self, index, item):
        super().insert(index, item)
        self._mutated()

    def pop(self, *args):
        value = super().pop(*args)
        self._mutated()
        return value

    def remove(self, item):
        super().remove(item)
        self._mutated()

    def clear(self):
        super().clear()
        self._mutated()

    def sort(self, *args, **kwargs):
        super().sort(*args, **kwargs)
        self._mutated()

    def reverse(self):
        super().reverse()
        self._mutated()

    def __setitem__(self, index, value):
        super().__setitem__(index, value)
        self._mutated()

    def __delitem__(self, index):
        super().__delitem__(index)
        self._mutated()

    def __iadd__(self, other):
        result = super().__iadd__(other)
        if not self._allow_append:
            self._mutated()
        return result

    def __imul__(self, other):
        result = super().__imul__(other)
        self._mutated()
        return result

    def __reduce_ex__(self, protocol):
        return list, (list(self),)

    def __reduce__(self):
        return list, (list(self),)
