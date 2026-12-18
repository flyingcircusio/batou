from batou import UpdateNeeded
from batou.component import Component


class FailAfterFirst(Component):
    """Gets scheduled only after `first` finished -- and then fails."""

    def configure(self):
        self.require("first-done")
        self.provide("fail-done", self)

    def verify(self):
        raise UpdateNeeded()

    def update(self):
        raise RuntimeError("Component `failafterfirst` always fails.")
