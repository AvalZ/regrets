import random
from collections import deque
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Set, Tuple

from engines.brzozowski.dfa import alphabet_for
from engines.brzozowski.re_ast import Re, NO_GOOD, derive, nullable, partition


PRINTABLE = [chr(c) for c in range(32, 128)]
MAX_REPEATS = 1000  # draws in a row without a new string before `sample` stops


def _transitions(alphabet: Sequence[str]) -> Callable[[Re], List[Tuple[Re, List[str]]]]:
    """Function listing the distinct derivatives of a state, each with the characters
    that lead to it. Results are cached per state."""
    alpha = tuple(alphabet)
    cache: Dict[Re, List[Tuple[Re, List[str]]]] = {}

    def transitions(state: Re) -> List[Tuple[Re, List[str]]]:
        out = cache.get(state)
        if out is None:
            groups: Dict[Re, List[str]] = {}
            for cls in partition(state, alpha):
                d = derive(cls[0], state)
                if d != NO_GOOD:
                    groups.setdefault(d, []).extend(cls)
            out = cache[state] = list(groups.items())
        return out

    return transitions


def generate(
    re: Re,
    n: int = 1,
    min_len: int = 1,
    max_len: int = 100,
    alphabet: Optional[Sequence[str]] = None,
) -> Iterator[str]:
    """BFS over the derivative graph; yield up to n distinct accepting strings.

    Groups the alphabet into derivative-equivalence classes per state, cached
    across BFS pops — so for a state revisited at many depths we only pay the
    `derive` calls once, not once per visit.

    The alphabet defaults to printable ASCII, then any other character the regex
    names (e.g. `\\r`), so printable samples come first.
    """
    if re == NO_GOOD:
        return
    if alphabet is None:
        alphabet = PRINTABLE + sorted(alphabet_for(re) - set(PRINTABLE))
    transitions = _transitions(alphabet)

    yielded = 0
    seen = set()
    visit_count = {(re, 0): 1}
    frontier = deque([(re, '')])
    while frontier and yielded < n:
        cur, path = frontier.popleft()
        if min_len <= len(path) <= max_len and nullable(cur) and path not in seen:
            seen.add(path)
            yield path
            yielded += 1
            if yielded >= n:
                return
        if len(path) >= max_len:
            continue
        for nxt, chars in transitions(cur):
            key = (nxt, len(path) + 1)
            cnt = visit_count.get(key, 0)
            if cnt >= n:
                continue
            remaining = n - cnt
            # Take up to `remaining` distinct representative chars from this class
            # so the surface output has variety without blowing up the frontier.
            take = chars if len(chars) <= remaining else chars[:remaining]
            for c in take:
                frontier.append((nxt, path + c))
            visit_count[key] = cnt + len(take)


def sample(
    re: Re,
    n: int = 1,
    min_len: int = 1,
    max_len: int = 100,
    alphabet: Optional[Sequence[str]] = None,
    rng: Optional[random.Random] = None,
) -> Iterator[str]:
    """Random walks over the derivative graph; yield up to n distinct accepting strings.

    Each step picks one of the next states at random, then one of the characters that
    lead to it, so rare branches show up as often as wide character classes. The result
    is varied, but not uniform over the language. DEL is only used where nothing else
    fits. Pass a seeded `rng` to repeat a run.

    A walk that cannot end in a match within `max_len` backtracks, and the states that
    failed are remembered, so constraints that are hard to meet do not discard whole walks.
    Stops early when no new string turns up in MAX_REPEATS draws in a row.
    """
    if re == NO_GOOD or min_len > max_len:
        return
    rng = rng or random.Random()
    transitions = _transitions(sorted(alphabet_for(re)) if alphabet is None else alphabet)
    failed: Set[Tuple[Re, int]] = set()

    def options(state: Re, length: int) -> list:
        """What to try from here, last one first. None means to stop and accept."""
        out: list = []
        if length < max_len:
            out = [t for t in transitions(state) if (t[0], length + 1) not in failed]
            rng.shuffle(out)
        if length >= min_len and nullable(state):
            # Stopping with this probability spreads the lengths of `.*` evenly.
            stop_now = rng.random() * (max_len - length + 1) < 1
            out.insert(len(out) if stop_now else 0, None)
        return out

    def walk() -> Optional[str]:
        path: List[str] = []
        stack = [(re, options(re, 0))]
        while stack:
            state, todo = stack[-1]
            if not todo:
                failed.add((state, len(path)))
                stack.pop()
                if path:
                    path.pop()
                continue
            choice = todo.pop()
            if choice is None:
                return ''.join(path)
            nxt, chars = choice
            if (nxt, len(path) + 1) in failed:
                continue
            path.append(rng.choice([c for c in chars if c != '\x7f'] or chars))
            stack.append((nxt, options(nxt, len(path))))
        return None

    seen: Set[str] = set()
    repeats = 0
    while len(seen) < n and repeats < MAX_REPEATS:
        s = walk()
        if s is None:
            return
        if s in seen:
            repeats += 1
            continue
        repeats = 0
        seen.add(s)
        yield s
