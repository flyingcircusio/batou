from batou import UpdateNeeded
from batou.component import Component


class Late(Component):
    """Leaves a marker file once it got deployed."""

    def verify(self):
        raise UpdateNeeded()

    def update(self):
        with open("deployed", "w") as f:
            f.write("deployed\n")
