"""Session undo/redo history based on compact database snapshots."""
from copy import deepcopy
from core.models import Idea, Goal, Category, Cluster, IdeaGoal, IdeaCategory, IdeaCluster, Connection

MODELS = (Idea, Goal, Category, Cluster, IdeaGoal, IdeaCategory, IdeaCluster, Connection)


def snapshot():
    return {model: [deepcopy(obj.__data__) for obj in model.select()] for model in MODELS}


def restore(state):
    db = Idea._meta.database
    with db.atomic():
        for model in reversed(MODELS):
            model.delete().execute()
        for model in MODELS:
            rows = state.get(model, [])
            if rows:
                model.insert_many(rows).execute()


class HistoryManager:
    def __init__(self, limit=80):
        self.entries = []
        self.cursor = 0
        self.limit = limit

    def push(self, label, before, after=None):
        after = after if after is not None else snapshot()
        if before == after:
            return
        self.entries = self.entries[:self.cursor]
        self.entries.append((label, before, after))
        if len(self.entries) > self.limit:
            self.entries.pop(0)
        self.cursor = len(self.entries)

    def can_undo(self):
        return self.cursor > 0

    def can_redo(self):
        return self.cursor < len(self.entries)

    def undo(self):
        if not self.can_undo():
            return None
        label, before, after = self.entries[self.cursor - 1]
        restore(before)
        self.cursor -= 1
        return label

    def redo(self):
        if not self.can_redo():
            return None
        label, before, after = self.entries[self.cursor]
        restore(after)
        self.cursor += 1
        return label
