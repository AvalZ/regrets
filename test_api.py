import itertools
import re

import pytest

import regrets


def test_generate_and_sample():
    r = regrets.from_string('[a-z]{5}')
    assert r.generate(2) == ['aaaaa', 'aaaab']
    out = r.sample(10, seed=1)
    assert len(set(out)) == 10
    assert all(re.fullmatch('[a-z]{5}', s) for s in out)
    assert out == r.sample(10, seed=1)


def test_intersect_mixes_patterns_and_objects():
    r = regrets.intersect('[a-z]{4}', regrets.from_string('xy', partial=True), regrets.negate('a.*'))
    assert r.matches('bxyc')
    assert not r.matches('axyc')
    assert not r.matches('bxc')
    assert all(r.matches(s) for s in r.sample(20))


def test_is_empty():
    assert regrets.intersect('[a-z]', '[^a-z]').is_empty()
    assert not regrets.negate('a').is_empty()


@pytest.mark.parametrize('r', [
    regrets.intersect('a*b*', '[ab]{3}'),
    regrets.negate('abc'),
    regrets.negate('a?'),
    regrets.from_string(r'\bab\b', partial=True),
    regrets.intersect('a', 'b'),
    regrets.intersect('a*', 'b*'),
])
def test_to_string_is_equivalent_in_re(r):
    flat = re.compile(r.to_string(), re.DOTALL)
    for k in range(5):
        for w in map(''.join, itertools.product('abc ', repeat=k)):
            assert bool(flat.fullmatch(w)) == r.matches(w), w
