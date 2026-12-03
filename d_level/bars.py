"""
BARS: the report's progress bars (tqdm)
"""

import tqdm


def _title(name):
    return name[:1].upper() + name[1:]


# the report's steps:
class Steps:
    def __init__(self, names, quiet=False):
        self.names = list(names)
        self.at = 0
        self.width = max(len(name) for name in self.names)
        self.disable = True if quiet else None
        self.bar = tqdm.tqdm(total=len(self.names), desc=self._desc(self.names[0]), unit="step", leave=False,
                             disable=self.disable)

    # fixed width for human eyeballs
    def _desc(self, name):
        return _title(name).ljust(self.width)

    def next(self):
        self.bar.update(1)
        self.at += 1
        if self.at < len(self.names):
            self.bar.set_description(self._desc(self.names[self.at]))

    # an inner bar for a loop with a known count, under the step bar
    def each(self, items, desc):
        items = list(items)
        return tqdm.tqdm(items, desc=self._desc(desc), total=len(items), unit="point", leave=False, position=1,
                         disable=self.disable)

    def close(self):
        self.bar.close()


# no bars:
class Silent:
    def next(self):
        pass

    def each(self, items, desc):
        return items

    def close(self):
        pass


SILENT = Silent()
