from batou import UpdateNeeded
from batou.component import Component


class Never(Component):
    """Depends on a component that fails, so it never gets deployed."""

    def configure(self):
        self.require("fail-done")

    def verify(self):
        raise UpdateNeeded()

    def update(self):
        with open("deployed", "w") as f:
            f.write("deployed\n")
