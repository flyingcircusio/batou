import time

from batou import UpdateNeeded
from batou.component import Component


class Slow(Component):
    """Takes a while, so it is still running when another component fails."""

    def verify(self):
        raise UpdateNeeded()

    def update(self):
        time.sleep(3)
        with open("deployed", "w") as f:
            f.write("deployed\n")
