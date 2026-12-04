"""Independent selection cells; file IDs are resolved only for the deletion list."""
class Checks:
    def __init__(self):
        self.cells = set()

    def set(self, pairs, cells, on):
        for row, side in cells:
            if row not in pairs or side not in ('a', 'b'):
                continue
            key = (row, side, pairs[row][side])
            if on:
                self.cells.add(key)
            else:
                self.cells.discard(key)

    def is_checked(self, pairs, row, side):
        return row in pairs and (row, side, pairs[row][side]) in self.cells

    def reconcile(self, pairs):
        self.cells = {(row, side, i) for row, side, i in self.cells
                      if row in pairs and pairs[row][side] == i}

    def clear(self):
        self.cells.clear()

    def file_ids(self):
        return {i for _, _, i in self.cells}

    def hidden_ids(self, rows):
        visible = {i for row, _, i in self.cells if row in rows}
        return self.file_ids() - visible

    def remove_files(self, ids):
        self.cells = {c for c in self.cells if c[2] not in ids}
