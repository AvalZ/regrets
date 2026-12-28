import itertools
import re as pyre

import pytest
from typer.testing import CliRunner

from main import app
from engines.brzozowski.parser import parse, parse_partial
from engines.brzozowski.re_ast import accepts, mk_and, mk_not


runner = CliRunner()


def _sample(re, n, seed=0, **kw):
    import random
    from engines.brzozowski.generator import sample
    return list(sample(re, n, rng=random.Random(seed), **kw))


@pytest.mark.parametrize('pattern', ['[a-z]{5}', '(foo|ba+r)*x', r'union\s+select', '.*', r'.*\bor\b.*', '(?!abc)[a-c]{3}'])
def test_sample_matches_and_is_distinct(pattern):
    out = _sample(parse(pattern), 50, max_len=15)
    assert out and len(out) == len(set(out))
    for s in out:
        assert 1 <= len(s) <= 15
        assert pyre.fullmatch(pattern, s, pyre.DOTALL), repr(s)


def test_sample_never_gets_stuck_on_tight_constraints():
    re = mk_and([parse('[a-z]{8}'), parse_partial('abc'), parse_partial('xyz')])
    out = _sample(re, 100)
    assert len(out) == 100
    assert all(len(s) == 8 and 'abc' in s and 'xyz' in s for s in out)


def test_sample_stops_when_there_is_nothing_more():
    assert sorted(_sample(parse('a|b|cd'), 10)) == ['a', 'b', 'cd']
    assert _sample(mk_and([parse('[a-z]{4}'), parse_partial('vwxyz')]), 5) == []
    assert _sample(parse('a{5}'), 5, max_len=4) == []
    assert _sample(parse('a?'), 5, min_len=0) in (['', 'a'], ['a', ''])


def test_sample_respects_length_bounds():
    lengths = {len(s) for s in _sample(parse('[a-z]*'), 300, min_len=3, max_len=8)}
    assert lengths == set(range(3, 9))


def test_cli_generate_seed():
    args = ['brzozowski', 'generate', '--matching', '[a-z]{8}', '-N', '3']
    first = runner.invoke(app, args + ['--seed', '1']).stdout
    assert first == runner.invoke(app, args + ['--seed', '1']).stdout
    assert first != runner.invoke(app, args + ['--seed', '2']).stdout
    assert len(runner.invoke(app, args + ['--random']).stdout.split()) == 3


@pytest.mark.parametrize('pattern', ['(a|b)*abb', '(ab|cb)*', 'a(b|c)d|e(b|c)d', '(a?b?){3}', 'a{2,4}|b+'])
@pytest.mark.parametrize('negated', [False, True])
def test_minimize_keeps_language_and_is_minimal(pattern, negated):
    from engines.brzozowski.dfa import build_dfa, minimize_dfa
    re = mk_not(parse(pattern)) if negated else parse(pattern)
    states, transitions, accepting, start = minimize_dfa(*build_dfa(re))

    def run(state, s):
        for c in s:
            state = next((d for d, chars in transitions.get(state, {}).items() if c in chars), None)
        return state in accepting

    words = [''.join(w) for k in range(6) for w in itertools.product('abcde', repeat=k)]
    assert all(run(start, w) == accepts(re, w) for w in words)
    # Minimal: some word tells every two states apart, and every state reaches a match.
    signatures = [tuple(run(s, w) for w in words) for s in range(len(states))]
    assert len(set(signatures)) == len(states)
    assert all(any(sig) for sig in signatures)


def test_cli_dfa_minimize():
    args = ['brzozowski', 'dfa', '--matching', 'a(b|c)d|e(b|c)d', '--matching', '.*']
    dead = ['brzozowski', 'dfa', '--matching', '[a-z]{4}', '--matching', '.*vwxyz.*', '--minimize']
    assert 'States (1):\n  0 [start]: ∅' in runner.invoke(app, dead).stdout
    assert 'States (4):' in runner.invoke(app, args + ['--minimize']).stdout
