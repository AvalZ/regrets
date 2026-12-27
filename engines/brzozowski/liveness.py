import time
from collections import deque
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Set, Tuple

from engines.brzozowski.dfa import MAX_STATES, PRINTABLE, alphabet_for
from engines.brzozowski.re_ast import (
    Re, OneOf, Kleene, ReCat, ReOr, NO_GOOD, char_classes, derive, nullable, partition,
)


MAX_SECONDS = 1.0


class SearchLimitExceeded(RuntimeError):
    """The search ran out of states or time before it could tell whether a match is reachable."""


def _search_alphabet(re: Re) -> Tuple[str, ...]:
    """`alphabet_for(re)` plus, if the regex names all of it, one character it does not
    name: `[^\\x00-\\x7f]` is satisfiable, just not in ASCII."""
    alphabet = alphabet_for(re)
    named = frozenset().union(*(cc.chars for cc in char_classes(re)))
    if alphabet <= named:
        alphabet |= {next(c for c in map(chr, range(128, 0xd800)) if c not in named)}
    return tuple(sorted(alphabet))


@lru_cache(maxsize=1 << 17)
def _plain_distance(re: Re) -> Optional[int]:
    """Length of the shortest match, read off the regex itself. None if `re` contains an
    intersection, complement or lookbehind, which can make it unsatisfiable."""
    if re == NO_GOOD:
        return None
    if isinstance(re, OneOf):
        return 1
    if isinstance(re, Kleene):
        return 0
    if isinstance(re, (ReCat, ReOr)):
        parts = [_plain_distance(r) for r in re.rs]
        if None in parts:
            return None
        return sum(parts) if isinstance(re, ReCat) else min(parts)
    return None


class Liveness:
    """Tells whether a derivative can still lead to a match, and how far it is.

    A residual regex can be unsatisfiable without being NO_GOOD: after `ab`,
    `[a-z]{3}&.*xy.*` leaves `[a-z]&.*xy.*`, which no string matches. Answers come
    from a breadth-first search over derivatives and are cached across calls. Each search
    is limited in states and time, so that stepping stays interactive on large regexes.
    """

    def __init__(self, re: Re, alphabet: Optional[Sequence[str]] = None, max_states: int = MAX_STATES,
                 max_seconds: float = MAX_SECONDS):
        self.alphabet: Tuple[str, ...] = _search_alphabet(re) if alphabet is None else tuple(sorted(alphabet))
        self.max_states = max_states
        self.max_seconds = max_seconds
        self._distance: Dict[Re, Optional[int]] = {NO_GOOD: None}
        self._successors: Dict[Re, List[Tuple[Re, str]]] = {}
        self._gave_up: Set[Re] = set()

    def successors(self, re: Re) -> List[Tuple[Re, str]]:
        """Distinct derivatives of `re`, each with the characters that lead to it."""
        out = self._successors.get(re)
        if out is None:
            groups: Dict[Re, List[str]] = {}
            for cls in partition(re, self.alphabet):
                d = derive(cls[0], re)
                if d != NO_GOOD:
                    groups.setdefault(d, []).extend(cls)
            out = [(d, ''.join(sorted(chars))) for d, chars in groups.items()]
            self._successors[re] = out
        return out

    def distance(self, re: Re) -> Optional[int]:
        """Length of the shortest string that `re` matches, or None if there is none."""
        return self._search(re, time.monotonic() + self.max_seconds)

    def _known(self, re: Re) -> bool:
        if re not in self._distance:
            d = 0 if nullable(re) else _plain_distance(re)
            if d is None:
                return False
            self._distance[re] = d
        return True

    def _search(self, re: Re, deadline: float) -> Optional[int]:
        if self._known(re):
            return self._distance[re]
        parent: Dict[Re, Optional[Re]] = {re: None}
        depth = {re: 0}
        queue = deque([re])
        best: Optional[int] = None
        best_state = re
        while queue:
            cur = queue.popleft()
            if best is not None and depth[cur] >= best:
                break
            if self._known(cur):
                rest = self._distance[cur]
                if rest is not None and (best is None or depth[cur] + rest < best):
                    best, best_state = depth[cur] + rest, cur
                continue
            if time.monotonic() > deadline:
                raise SearchLimitExceeded(f'search took longer than {self.max_seconds:g} s')
            for nxt, _ in self.successors(cur):
                if nxt not in parent:
                    if len(parent) >= self.max_states:
                        raise SearchLimitExceeded(f'more than {self.max_states} states searched')
                    parent[nxt] = cur
                    depth[nxt] = depth[cur] + 1
                    queue.append(nxt)
        if best is None:
            for state in parent:
                self._distance[state] = None
            return None
        # Every state on a shortest path has an exact distance too.
        state: Optional[Re] = best_state
        while state is not None:
            self._distance[state] = best - depth[state]
            state = parent[state]
        return best

    def is_dead(self, re: Re) -> bool:
        """True if no string matches `re`. A search that hits the limit counts as alive,
        and is not repeated for the same regex."""
        if re in self._gave_up:
            return False
        try:
            return self.distance(re) is None
        except SearchLimitExceeded:
            self._gave_up.add(re)
            return False

    def next_chars(self, re: Re) -> List[Tuple[str, Optional[int]]]:
        """Characters that keep a match reachable, grouped by resulting state, with the
        number of characters still needed after them (None if the search hit the limit)."""
        out: List[Tuple[str, Optional[int]]] = []
        deadline = time.monotonic() + self.max_seconds
        for nxt, chars in self.successors(re):
            try:
                left = self._search(nxt, deadline)
                if left is None:
                    continue
            except SearchLimitExceeded:
                left = None
            out.append((chars, left))
        return out

    def shortest_completion(self, re: Re) -> Optional[str]:
        """A shortest string that `re` matches, or None if there is none."""
        left = self.distance(re)
        if left is None:
            return None
        out = ''
        while left:
            left -= 1
            re, chars = next((n, cs) for n, cs in self.successors(re) if self.distance(n) == left)
            out += min(chars, key=lambda c: (c not in PRINTABLE, c))
        return out
