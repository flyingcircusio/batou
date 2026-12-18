from batou import UpdateNeeded
from batou.component import Component


class Fail(Component):
    """Fails as soon as it gets deployed."""

    def verify(self):
        raise UpdateNeeded()

    def update(self):
        raise RuntimeError("Component `fail` always fails.")
