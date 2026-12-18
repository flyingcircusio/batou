from batou import UpdateNeeded
from batou.component import Component


class First(Component):
    def configure(self):
        self.provide("first-done", self)

    def verify(self):
        raise UpdateNeeded()

    def update(self):
        with open("deployed", "w") as f:
            f.write("deployed\n")
