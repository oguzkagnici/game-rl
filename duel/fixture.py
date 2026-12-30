"""Synthetic sealed-bid task for checking seat order, hidden state and optional actions."""

import random

SCHEMA = "bidding-test-v1"
ACTIONS, FEATURES = 5, 14


class Game:
    def __init__(self, seed, first, expanded):
        rng = random.Random(seed)
        self.prizes = [rng.randint(1, 5) for _ in range(5)]
        self.first = self.player = first
        self.expanded = expanded
        self.budget = [7, 7]
        self.score = [0, 0]
        self.pending = None
        self.turn = 0

    def observation(self):
        p = self.player
        # The first bid stays private until both seats have acted.
        return [
            self.turn / 5,
            self.prizes[self.turn] / 5,
            self.budget[p] / 7,
            self.budget[1 - p] / 7,
            self.score[p] / 25,
            self.score[1 - p] / 25,
            int(self.pending is not None),
            int(self.expanded),
            *[int(self.prizes[self.turn] == v) for v in range(1, 6)],
            (self.score[p] - self.score[1 - p]) / 25,
        ]

    def legal(self):
        return list(range(min(self.budget[self.player], 4 if self.expanded else 2) + 1))

    def step(self, action):
        if action not in self.legal():
            raise ValueError(action)
        if self.pending is None:
            self.pending = action
            self.player ^= 1
            return None
        a, b = self.pending, action
        self.budget[self.first] -= a
        self.budget[self.player] -= b
        if a != b:
            self.score[self.first if a > b else self.player] += self.prizes[self.turn]
        self.turn += 1
        self.pending = None
        self.first ^= 1
        self.player = self.first
        if self.turn == len(self.prizes):
            return 2 if self.score[0] == self.score[1] else int(self.score[1] > self.score[0])
        return None
