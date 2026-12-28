"""Python API for the Brzozowski engine.

    import regrets

    r = regrets.intersect("[a-z]{5}", regrets.from_string("ab", partial=True))
    r.sample(3)       # three random matches
    r.to_string()     # a single regex for the intersection
"""
import random
from typing import List, Optional, Union

from engines.brzozowski.dfa import build_dfa, dfa_to_regex, minimize_dfa
from engines.brzozowski.generator import generate, sample
from engines.brzozowski.parser import parse, parse_partial
from engines.brzozowski.pretty import pretty
from engines.brzozowski.re_ast import ALL_GOOD, EPS, NO_GOOD, Re, accepts, mk_and, mk_not

__all__ = ["Regex", "from_string", "intersect", "negate"]


class Regex:
    """A set of strings, built with `from_string`, `intersect` and `negate`.

    Matching is always on the whole string, and `.` also matches newlines.
    """

    def __init__(self, ast: Re):
        self._ast = ast

    def __repr__(self) -> str:
        return f"<Regex {pretty(self._ast)}>"

    def matches(self, string: str) -> bool:
        """True if the whole string matches."""
        return accepts(self._ast, string)

    def is_empty(self) -> bool:
        """True if no string matches, e.g. for the intersection of `[a-z]` and `[0-9]`.
        Explores the whole DFA, over printable ASCII and the characters the regex names."""
        _, _, accepting, _ = build_dfa(self._ast)
        return not accepting

    def generate(self, n: int = 1, min_len: int = 1, max_len: int = 20) -> List[str]:
        """Up to n matches, shortest first. The same call always returns the same strings."""
        return list(generate(self._ast, n=n, min_len=min_len, max_len=max_len))

    def sample(self, n: int = 1, min_len: int = 1, max_len: int = 20, seed: Optional[int] = None) -> List[str]:
        """Up to n distinct random matches. Pass a seed to get the same ones again."""
        return list(sample(self._ast, n=n, min_len=min_len, max_len=max_len, rng=random.Random(seed)))

    def to_string(self) -> str:
        """A single regex for the same strings, without intersections, complements or
        lookarounds. Use it with `re.fullmatch` and `re.DOTALL`."""
        flat = dfa_to_regex(*minimize_dfa(*build_dfa(self._ast)))
        if flat == NO_GOOD:
            return "(?!)"  # matches nothing
        return "" if flat == EPS else pretty(flat)


def from_string(pattern: str, partial: bool = False) -> Regex:
    """Regex from a pattern. With `partial`, strings only need to contain a match."""
    return Regex(parse_partial(pattern) if partial else parse(pattern))


def _ast_of(regex: Union[str, Regex]) -> Re:
    return parse(regex) if isinstance(regex, str) else regex._ast


def intersect(*regexes: Union[str, Regex]) -> Regex:
    """Strings that match all the given patterns or `Regex` objects."""
    return Regex(mk_and([_ast_of(r) for r in regexes]) if regexes else ALL_GOOD)


def negate(regex: Union[str, Regex]) -> Regex:
    """Strings that do not match the given pattern or `Regex` object."""
    return Regex(mk_not(_ast_of(regex)))
