from typing import FrozenSet, List, Optional, Tuple

from .liveness import Liveness
from .re_ast import Re, NO_GOOD, nullable, derive
from .pretty import pretty


def _tag(re: Re) -> str:
    return 'MATCH' if nullable(re) else 'partial'


def _final_tag(re: Re) -> str:
    return 'MATCH' if nullable(re) else 'DEAD'


class DeriveSession:
    """Linear step-by-step derivation with optional undo/redo.

    History entries are (char, prev_re, prev_dead) tuples.  step() pushes onto
    _undo and clears _redo (branching semantics).  back() pops _undo to _redo;
    forward() pops _redo to _undo.  Stepping while dead is a no-op so that
    history stays in sync with `consumed`.

    The session is dead as soon as no continuation can match, even if the residual
    regex is not syntactically empty. With `check_dead_ends=False` steps skip that search,
    and the session is dead only once the residual regex is empty."""

    def __init__(self, re: Re, check_dead_ends: bool = True):
        self._initial: Re = re
        self._liveness = Liveness(re)
        self.alphabet: FrozenSet[str] = frozenset(self._liveness.alphabet)
        self.re: Re = re
        self.consumed: str = ''
        self._check_dead_ends = check_dead_ends
        self.dead: bool = self._is_dead(re)
        self._undo: List[Tuple[str, Re, bool]] = []
        self._redo: List[Tuple[str, Re, bool]] = []

    def _is_dead(self, re: Re) -> bool:
        return self._liveness.is_dead(re) if self._check_dead_ends else re == NO_GOOD

    def tag(self) -> str:
        return 'DEAD' if self.dead else _tag(self.re)

    def pretty(self) -> str:
        return '∅' if self.dead else pretty(self.re)

    def next_chars(self) -> List[Tuple[str, Optional[int]]]:
        """See `Liveness.next_chars`. Without the dead-end check, these are just the
        characters that do not empty the regex, at an unknown distance (None)."""
        if self.dead:
            return []
        if not self._check_dead_ends:
            return [(chars, None) for _, chars in self._liveness.successors(self.re)]
        return self._liveness.next_chars(self.re)

    def shortest_completion(self) -> Optional[str]:
        """See `Liveness.shortest_completion`."""
        return None if self.dead else self._liveness.shortest_completion(self.re)

    def snapshot(self) -> dict:
        return {
            'consumed': self.consumed,
            'pretty': self.pretty(),
            'tag': self.tag(),
            'dead': self.dead,
            'can_back': bool(self._undo),
            'can_forward': bool(self._redo),
        }

    def step(self, c: str) -> dict:
        if self.dead:
            return {
                'char': c, 'pretty': self.pretty(), 'tag': 'DEAD', 'dead': True,
                'can_back': bool(self._undo), 'can_forward': False,
            }
        self._undo.append((c, self.re, self.dead))
        self._redo.clear()
        self.re = derive(c, self.re)
        self.consumed += c
        if self._is_dead(self.re):
            self.dead = True
            return {'char': c, 'pretty': '∅', 'tag': 'DEAD', 'dead': True,
                    'can_back': True, 'can_forward': False}
        return {'char': c, 'pretty': pretty(self.re), 'tag': _tag(self.re), 'dead': False,
                'can_back': True, 'can_forward': False}

    def back(self) -> bool:
        if not self._undo:
            return False
        c, prev_re, prev_dead = self._undo.pop()
        self._redo.append((c, self.re, self.dead))
        self.re = prev_re
        self.dead = prev_dead
        self.consumed = self.consumed[:-1]
        return True

    def forward(self) -> bool:
        if not self._redo:
            return False
        c, next_re, next_dead = self._redo.pop()
        self._undo.append((c, self.re, self.dead))
        self.re = next_re
        self.dead = next_dead
        self.consumed += c
        return True

    def reset(self) -> None:
        self.re = self._initial
        self.consumed = ''
        self.dead = self._is_dead(self._initial)
        self._undo.clear()
        self._redo.clear()

    def eof(self) -> dict:
        return {'pretty': pretty(self.re), 'tag': _final_tag(self.re)}
