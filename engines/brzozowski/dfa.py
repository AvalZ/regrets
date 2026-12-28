from collections import OrderedDict
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

from engines.brzozowski.re_ast import (
    Re, OneOf, CharClass, EPS, NO_GOOD,
    nullable, derive, char_classes, partition, mk_cat, mk_or, mk_kleene,
)


PRINTABLE: FrozenSet[str] = frozenset(chr(c) for c in range(32, 128))
MAX_STATES = 1000


def alphabet_for(re: Re) -> FrozenSet[str]:
    """Printable ASCII plus every character the regex names, so that patterns
    such as `\\r\\n` or `[^\\n]` are not explored as if those did not exist."""
    return PRINTABLE.union(*(cc.chars for cc in char_classes(re)))


def chars_to_re(chars: FrozenSet[str], alphabet: FrozenSet[str]) -> Re:
    if chars == alphabet:
        return OneOf(CharClass(frozenset(), negated=True))  # "."
    complement = alphabet - chars
    if len(complement) < len(chars):
        return OneOf(CharClass(frozenset(complement), negated=True))
    return OneOf(CharClass(frozenset(chars), negated=False))


def build_dfa(start: Re, alphabet: Optional[FrozenSet[str]] = None):
    """DFA via Brzozowski derivatives. Transitions carry char classes. Different regexes
    for the same language count as different states: see `minimize_dfa`.
    The alphabet defaults to `alphabet_for(start)`.

    Returns (states, transitions, accepts, start_id) where
      states: List[Re]
      transitions: Dict[src_id, Dict[dst_id, frozenset]]
      accepts: Set[int]
      start_id: int
    """
    if alphabet is None:
        alphabet = alphabet_for(start)
    alpha_sorted = tuple(sorted(alphabet))
    states: List[Re] = [start]
    index = {start: 0}
    transitions: Dict[int, Dict[int, FrozenSet[str]]] = {}
    queue = [0]
    while queue:
        i = queue.pop(0)
        s = states[i]
        groups: Dict[Re, Set[str]] = {}
        for cls in partition(s, alpha_sorted):
            d = derive(cls[0], s)
            if d == NO_GOOD:
                continue
            groups.setdefault(d, set()).update(cls)
        for target, chars in groups.items():
            if target not in index:
                if len(states) >= MAX_STATES:
                    raise RuntimeError(f"DFA exceeded {MAX_STATES} states — pattern too complex")
                index[target] = len(states)
                states.append(target)
                queue.append(index[target])
            transitions.setdefault(i, {})[index[target]] = frozenset(chars)
    accepts = {i for i, s in enumerate(states) if nullable(s)}
    return states, transitions, accepts, 0


def minimize_dfa(
    states: List[Re],
    transitions: Dict[int, Dict[int, FrozenSet[str]]],
    accepts: Set[int],
    start_id: int,
):
    """Smallest DFA for the same language, in the format of `build_dfa`.

    Drops the states that cannot reach a match, then splits accepting from other states
    until the states of each block agree on where every character leads (Moore's
    algorithm). Each block is represented by its first state.
    """
    predecessors: Dict[int, Set[int]] = {}
    for src, outs in transitions.items():
        for dst in outs:
            predecessors.setdefault(dst, set()).add(src)
    live = set(accepts)
    stack = list(accepts)
    while stack:
        for p in predecessors.get(stack.pop(), ()):
            if p not in live:
                live.add(p)
                stack.append(p)
    if start_id not in live:
        return [NO_GOOD], {}, set(), 0
    order = [start_id] + [s for s in range(len(states)) if s in live and s != start_id]

    def by_block(s: int, block: Dict[int, int]) -> Dict[int, FrozenSet[str]]:
        outs: Dict[int, FrozenSet[str]] = {}
        for dst, chars in transitions.get(s, {}).items():
            if dst in live:
                outs[block[dst]] = outs.get(block[dst], frozenset()) | chars
        return outs

    block = {s: int(s in accepts) for s in order}
    n_blocks = len(set(block.values()))
    while True:
        ids: Dict[tuple, int] = {}
        block = {
            s: ids.setdefault((block[s], frozenset(by_block(s, block).items())), len(ids))
            for s in order
        }
        if len(ids) == n_blocks:
            break
        n_blocks = len(ids)

    first: Dict[int, int] = {}
    for s in order:
        first.setdefault(block[s], s)
    new_transitions = {}
    for b, s in first.items():
        outs = by_block(s, block)
        if outs:
            new_transitions[b] = outs
    return (
        [states[s] for s in first.values()],
        new_transitions,
        {b for b, s in first.items() if s in accepts},
        block[start_id],
    )


def dfa_to_regex(
    states: List[Re],
    transitions: Dict[int, Dict[int, FrozenSet[str]]],
    accepts: Set[int],
    start_id: int,
    alphabet: Optional[FrozenSet[str]] = None,
) -> Re:
    """State-elimination: collapse the DFA into a single regex."""
    n = len(states)
    if n == 0 or not accepts:
        return NO_GOOD
    if alphabet is None:
        alphabet = alphabet_for(states[start_id])
    labels: Dict[int, Dict[int, Re]] = {}
    for src, outs in transitions.items():
        for dst, chars in outs.items():
            labels.setdefault(src, {})[dst] = chars_to_re(chars, alphabet)
    START = n
    FINAL = n + 1
    labels.setdefault(START, {})[start_id] = EPS
    for a in accepts:
        labels.setdefault(a, {})[FINAL] = EPS
    for s in range(n):
        self_out = labels.get(s, {})
        self_loop = self_out.pop(s, None)
        star = mk_kleene(self_loop) if self_loop is not None else EPS
        predecessors = [p for p, outs in labels.items() if s in outs and p != s]
        successors = list(self_out.keys())
        for p in predecessors:
            r_ps = labels[p].pop(s)
            for q in successors:
                r_sq = self_out[q]
                parts = [r_ps]
                if self_loop is not None:
                    parts.append(star)
                parts.append(r_sq)
                new_edge = mk_cat(parts)
                existing = labels.get(p, {}).get(q)
                combined = mk_or([existing, new_edge]) if existing is not None else new_edge
                labels.setdefault(p, {})[q] = combined
        labels.pop(s, None)
    return labels.get(START, {}).get(FINAL, NO_GOOD)
