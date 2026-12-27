import itertools
import re as pyre

import pytest
from typer.testing import CliRunner

from main import app
from engines.brzozowski.re_ast import (
    partition,
    NO_GOOD, ALL_GOOD, EPS,
    accepts, derive, nullable, mk_and, mk_not,
)
from engines.brzozowski.parser import parse, parse_partial
from engines.brzozowski.generator import generate
from engines.brzozowski.pretty import pretty


CASES = [
    # Literals
    ("a", "a", True), ("a", "b", False),
    ("abc", "abc", True), ("abc", "ab", False),
    # Alternation
    ("a|b", "a", True), ("a|b", "b", True), ("a|b", "c", False),
    # Quantifiers
    ("a*", "", True), ("a*", "aaaa", True),
    ("a+", "", False), ("a+", "a", True),
    ("a?", "", True), ("a?", "a", True), ("a?", "aa", False),
    ("a{2,3}", "a", False), ("a{2,3}", "aa", True),
    ("a{2,3}", "aaa", True), ("a{2,3}", "aaaa", False),
    # Any char
    (".", "x", True), (".", "", False),
    # Char classes
    ("[abc]", "a", True), ("[abc]", "d", False),
    ("[^abc]", "d", True), ("[^abc]", "a", False),
    ("[a-z]", "m", True), ("[a-z]", "M", False),
    # Categories
    (r"\d", "5", True), (r"\d", "a", False),
    (r"\D", "a", True), (r"\D", "5", False),
    (r"\w", "_", True), (r"\w", "-", False),
    (r"\W", "-", True),
    (r"\s", " ", True), (r"\s", "x", False),
    # Concat + groups
    ("(ab)+", "abab", True), ("(ab)+", "aba", False),
    # Negated literal
    ("[^a]", "b", True), ("[^a]", "a", False),
    # Lookaheads: body only needs to match a prefix, not the whole remainder
    (r"(?=.*\d).{8,}", "P1ssword", True),     # digit in the middle
    (r"(?=.*\d).{8,}", "Password1", True),    # digit at end
    (r"(?=.*\d).{8,}", "P1sswordX", True),    # digit early
    (r"(?=.*\d).{8,}", "Password", False),    # no digit
    (r"(?=.*[A-Z]).{8,}", "Password1", True),
    (r"(?=.*[A-Z]).{8,}", "password1", False),
    (r"(?=.*[A-Z])(?=.*\d).{8,}", "Password1", True),
    (r"(?=.*[A-Z])(?=.*\d).{8,}", "password1", False),
    (r"(?=.*a).{3}", "bab", True),
    (r"(?=.*a).{3}", "bbb", False),
    (r"(?!abc).{3}", "abc", False),
    (r"(?!abc).{3}", "xyz", True),
]


@pytest.mark.parametrize("pattern,sample,expected", CASES)
def test_accepts_matches_python_re(pattern, sample, expected):
    assert bool(pyre.fullmatch(pattern, sample)) == expected
    assert accepts(parse(pattern), sample) == expected


def test_empty_regex_raises():
    with pytest.raises(ValueError):
        parse("")


@pytest.mark.parametrize("pattern", [r"(?m)^a", r"(?m)a$", r"(?:a\b)*b", r"(?<=^a)b"])
def test_unsupported_assertions_raise(pattern):
    with pytest.raises(NotImplementedError):
        parse(pattern)


def test_derive_dead_state():
    assert derive('x', parse("abc")) == NO_GOOD


def test_derive_progresses_through_literal():
    re = parse("abc")
    re = derive('a', re)
    assert not nullable(re)
    re = derive('b', re)
    assert not nullable(re)
    re = derive('c', re)
    assert nullable(re)


def test_intersection_via_mk_and():
    re = mk_and([parse(r"[a-z]+"), parse(r".*z.*")])
    assert accepts(re, "zaz")
    assert accepts(re, "z")
    assert not accepts(re, "abc")  # no z
    assert not accepts(re, "Z")    # uppercase


def test_negation_via_mk_not():
    re = mk_and([parse(r".{3}"), mk_not(parse(r"abc"))])
    assert accepts(re, "abd")
    assert not accepts(re, "abc")
    assert not accepts(re, "ab")


def test_generate_smoke():
    samples = list(generate(parse(r"[a-c]{3}"), n=5, min_len=3, max_len=3))
    assert len(samples) == 5
    for s in samples:
        assert pyre.fullmatch(r"[a-c]{3}", s)


def test_generate_intersection():
    re = mk_and([parse(r"[a-z]{1,4}"), parse(r".*z.*")])
    samples = list(generate(re, n=3, min_len=1, max_len=4))
    assert samples
    for s in samples:
        assert pyre.fullmatch(r"[a-z]{1,4}", s)
        assert 'z' in s


def test_generate_negation():
    re = mk_and([parse(r"[a-c]{3}"), mk_not(parse(r"abc"))])
    samples = list(generate(re, n=3, min_len=3, max_len=3))
    assert samples
    for s in samples:
        assert pyre.fullmatch(r"[a-c]{3}", s)
        assert s != "abc"


def test_generate_unsat():
    re = mk_and([parse(r"a"), mk_not(parse(r"a"))])
    assert list(generate(re, n=3, min_len=1, max_len=3)) == []


def test_mk_not_all_good_collapses_to_no_good():
    # ~.* accepts no string at all (including ε), so it must collapse to NO_GOOD.
    assert mk_not(ALL_GOOD) == NO_GOOD
    # And via parse of a pattern semantically equivalent to .*
    assert mk_not(parse(".*")) == NO_GOOD


def test_pretty_basic():
    assert pretty(parse("abc")) == "abc"
    assert pretty(parse(".")) == "."
    assert pretty(parse("a*")) == "a*"
    assert pretty(EPS) == "ε"
    assert pretty(NO_GOOD) == "∅"
    assert pretty(ALL_GOOD) == ".*"


def test_pretty_charclass_compact():
    out = pretty(parse("[a-z]"))
    assert out == "[a-z]"


@pytest.mark.parametrize("pattern,expected", [
    ("a+", "a+"),
    ("a?", "a?"),
    ("a{3}", "a{3}"),
    ("a{2,5}", "a{2,5}"),
    ("[a-z]{1,3}", "[a-z]{1,3}"),
    ("abc", "abc"),
])
def test_pretty_quantifier_shortcuts(pattern, expected):
    assert pretty(parse(pattern)) == expected


def test_pretty_multi_alt_with_eps_collapses_to_optional():
    from engines.brzozowski.re_ast import ReOr, EPS as _EPS
    re = ReOr((_EPS, parse("a"), parse("b"), parse("c")))
    assert pretty(re) == "(a|b|c)?"


runner = CliRunner()


def test_cli_generate_smoke():
    result = runner.invoke(app, ['brzozowski', 'generate', '--matching', '[0-9]{3}', '-N', '1'])
    assert result.exit_code == 0
    assert pyre.fullmatch(r'[0-9]{3}', result.stdout.strip())


def test_cli_generate_unsat_message():
    result = runner.invoke(app, [
        'brzozowski', 'generate',
        '--matching', 'a', '--not-matching', 'a',
        '--min-len', '1', '--max-len', '1',
    ])
    assert result.exit_code == 0
    assert 'No available samples' in result.stdout


def test_cli_derive_match():
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='abc\n\n',
    )
    assert result.exit_code == 0
    assert 'MATCH' in result.stdout


def test_cli_derive_dead_marks_position():
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='abx\n',
    )
    assert result.exit_code == 0
    assert 'DEAD' in result.stdout
    assert 'pos 2' in result.stdout


def test_cli_derive_empty_line_on_non_nullable_is_dead():
    # Anchored fullmatch: hitting Enter on a partial state == empty input → DEAD.
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='a\n\n',
    )
    assert result.exit_code == 0
    assert 'ε [DEAD]' in result.stdout
    assert 'partial' in result.stdout  # the 'a' step still shows partial


def test_cli_derive_empty_line_on_nullable_is_match():
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='abc\n\n',
    )
    assert result.exit_code == 0
    assert 'ε [MATCH]' in result.stdout


def test_cli_derive_prompt_prefix_shows_consumed():
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='ab\nc\n\n',
    )
    assert result.exit_code == 0
    assert 'ab>' in result.stdout
    assert 'abc>' in result.stdout


def test_cli_derive_pending_exit_requires_two_empties():
    # First empty: prints hint. Second empty: exits.
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='\n\n',
    )
    assert result.exit_code == 0
    assert '(empty line again to exit)' in result.stdout


def test_derive_session_back_forward_reset():
    from engines.brzozowski.derive_session import DeriveSession
    s = DeriveSession(parse('abc'))
    assert s.snapshot()['can_back'] is False
    s.step('a'); s.step('b')
    assert s.consumed == 'ab'
    snap = s.snapshot()
    assert snap['can_back'] is True and snap['can_forward'] is False
    assert s.back() is True
    assert s.consumed == 'a'
    assert s.snapshot()['can_forward'] is True
    assert s.forward() is True
    assert s.consumed == 'ab'
    # Branching invalidates redo: step a new char after back clears _redo.
    s.back()
    s.step('x')  # diverges from 'b'; goes DEAD ('abc' doesn't accept 'ax')
    assert s.dead is True
    assert s.snapshot()['can_forward'] is False
    # Recover via back.
    s.back()
    assert s.dead is False
    assert s.consumed == 'a'
    # Reset clears everything.
    s.reset()
    assert s.consumed == '' and not s.dead
    assert s.snapshot()['can_back'] is False and s.snapshot()['can_forward'] is False


def test_derive_session_back_at_start_is_noop():
    from engines.brzozowski.derive_session import DeriveSession
    s = DeriveSession(parse('abc'))
    assert s.back() is False
    assert s.forward() is False


def test_derive_session_step_when_dead_is_noop():
    from engines.brzozowski.derive_session import DeriveSession
    s = DeriveSession(parse('abc'))
    s.step('x')  # immediate dead
    assert s.dead is True
    consumed_before = s.consumed
    r = s.step('y')  # should be no-op
    assert r['dead'] is True
    assert s.consumed == consumed_before


def test_cli_derive_back_command():
    # Type 'ab', back, evaluate fullmatch — should report partial 'a' (not match yet).
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='ab\n:back\n\n\n',
    )
    assert result.exit_code == 0
    assert '[BACK]' in result.stdout
    # After back, prompt prefix is 'a>' (one char rolled back).
    assert 'a>' in result.stdout


def test_cli_derive_back_recovers_from_dead():
    # Hit DEAD, then :back — session should still be alive.
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='abx\n:back\n\n\n',
    )
    assert result.exit_code == 0
    assert 'DEAD' in result.stdout
    assert '[BACK]' in result.stdout


def test_cli_derive_forward_command():
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='ab\n:back\n:fwd\n\n\n',
    )
    assert result.exit_code == 0
    assert '[BACK]' in result.stdout
    assert '[FWD]' in result.stdout


def test_cli_derive_reset_command():
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'abc'],
        input='ab\n:reset\n\n\n',
    )
    assert result.exit_code == 0
    assert '[RESET]' in result.stdout


def test_cli_show_resolves_to_dfa_regex():
    # DFA resolution should flatten [a-z]+ ∧ .*z.* to a single regex with a z in it.
    result = runner.invoke(app, [
        'brzozowski', 'show',
        '--matching', '[a-z]+', '--matching', '.*z.*',
    ])
    assert result.exit_code == 0
    out = result.stdout.strip()
    assert 'z' in out
    # State-elimination drops the & / ~ meta operators (everything is literal regex now).
    assert '&' not in out
    assert '~' not in out


def test_cli_show_negation_expanded():
    result = runner.invoke(app, ['brzozowski', 'show', '--not-matching', 'abc'])
    assert result.exit_code == 0
    out = result.stdout.strip()
    assert '~' not in out  # elimination turns ~abc into an explicit alternation


def test_cli_show_trivial_passthrough():
    result = runner.invoke(app, ['brzozowski', 'show', '--matching', 'abc'])
    assert result.exit_code == 0
    assert result.stdout.strip() == 'abc'


def test_cli_show_debug():
    result = runner.invoke(app, ['brzozowski', 'show', '--matching', 'abc', '--debug'])
    assert result.exit_code == 0
    assert 'ReCat' in result.stdout or 'OneOf' in result.stdout


def test_cli_dfa_prints_states_and_transitions():
    result = runner.invoke(app, ['brzozowski', 'dfa', '--matching', 'abc'])
    assert result.exit_code == 0
    assert 'States' in result.stdout
    assert 'Transitions' in result.stdout
    assert 'start' in result.stdout
    assert 'accept' in result.stdout
    assert '-->' in result.stdout


def test_dfa_to_regex_semantics_match_original():
    # Resolved regex should accept the same strings as the intersection.
    from engines.brzozowski.dfa import build_dfa, dfa_to_regex
    original = mk_and([parse(r"[a-c]{1,3}"), parse(r".*b.*")])
    resolved = dfa_to_regex(*build_dfa(original))
    for s in ['b', 'ab', 'bc', 'abc', 'bcb']:
        assert accepts(original, s) == accepts(resolved, s)
    for s in ['a', 'c', 'ac', '', 'aaa', 'ccc']:
        assert accepts(original, s) == accepts(resolved, s)


def test_lookahead_is_and_constraint():
    # (?=X) behaves like full-string AND with X.
    re = parse(r"(?=.*a.*)(?=.*b.*).*")
    assert accepts(re, "ab")
    assert accepts(re, "ba")
    assert accepts(re, "cab")
    assert not accepts(re, "a")
    assert not accepts(re, "b")
    assert not accepts(re, "")


def test_negative_lookahead_is_not_constraint():
    # (?!X) behaves like full-string NOT X, intersected with the surrounding regex.
    re = parse(r"(?!abc).{1,3}")
    assert accepts(re, "abd")
    assert accepts(re, "ab")
    assert not accepts(re, "abc")


def test_lookahead_equivalent_to_mk_and():
    a = parse(r"(?=[a-z]+)(?=.*z.*).{1,4}")
    b = mk_and([parse(r"[a-z]+"), parse(r".*z.*"), parse(r".{1,4}")])
    for s in ["z", "az", "zaz", "abcd", "Z", "", "aaaaa"]:
        assert accepts(a, s) == accepts(b, s)


def test_lookahead_is_positional():
    # Lookahead constrains the suffix consumed after its position.
    assert accepts(parse(r"a(?=.)b"), "ab")
    assert not accepts(parse(r"a(?=x)b"), "ab")  # suffix "b" must also match "x"
    assert accepts(parse(r"a(?!x)b"), "ab")      # suffix "b" must not match "x"
    assert not accepts(parse(r"a(?!b)b"), "ab")  # suffix "b" matches "b", negated fails


def test_fixed_width_multichar_lookbehind():
    # (?<=ab)c : prev two chars are 'ab', then 'c'.
    assert accepts(parse(r"ab(?<=ab)c"), "abc") is True
    assert accepts(parse(r"a(?<=ab)c"), "abc") is False     # only one char consumed before LB
    assert accepts(parse(r"xb(?<=ab)c"), "xbc") is False    # prev two are 'xb', not 'ab'
    assert accepts(parse(r"..(?<=ab)c"), "abc") is True
    assert accepts(parse(r"..(?<=ab)c"), "bac") is False
    # negative
    assert accepts(parse(r"ab(?<!ab)c"), "abc") is False
    assert accepts(parse(r"xb(?<!ab)c"), "xbc") is True


def test_variable_width_alternation_lookbehind():
    # (?<=a|bb): prev ends in 'a' or 'bb' (different widths).
    assert accepts(parse(r"a(?<=a|bb)c"), "ac") is True
    assert accepts(parse(r"bb(?<=a|bb)c"), "bbc") is True
    assert accepts(parse(r"ab(?<=a|bb)c"), "abc") is False  # prefix 'ab' ends in 'b', not 'a' or 'bb'
    assert accepts(parse(r"xb(?<=a|bb)c"), "xbc") is False


def test_quantified_lookbehind():
    # (?<=a+): prev ends in one or more a's.
    assert accepts(parse(r"a(?<=a+)b"), "ab") is True
    assert accepts(parse(r"aa(?<=a+)b"), "aab") is True
    assert accepts(parse(r"aaa(?<=a+)b"), "aaab") is True
    assert accepts(parse(r"x(?<=a+)b"), "xb") is False
    assert accepts(parse(r"xa(?<=a+)b"), "xab") is True   # ends in 'a'
    # (?<=a*): always satisfied (a* matches empty).
    assert accepts(parse(r"(?<=a*)b"), "b") is True
    assert accepts(parse(r"x(?<=a*)b"), "xb") is True


def test_variable_width_negative_lookbehind():
    # (?<!ab): prev does NOT end in 'ab'.
    assert accepts(parse(r"ab(?<!ab)c"), "abc") is False
    assert accepts(parse(r"xb(?<!ab)c"), "xbc") is True
    assert accepts(parse(r"(?<!ab)c"), "c") is True       # at start, no prefix to end in 'ab'
    assert accepts(parse(r"a(?<!ab)c"), "ac") is True     # 'a' doesn't end in 'ab'


def test_fixed_width_lookbehind():
    # (?<=a)b : prev char is 'a', then 'b'.
    assert accepts(parse(r"(?<=a)b"), "b") is False      # no prev char
    assert accepts(parse(r"a(?<=a)b"), "ab") is True
    assert accepts(parse(r"x(?<=a)b"), "xb") is False    # prev is 'x'
    # (?<!a)b : prev char is not 'a' (or no prev), then 'b'.
    assert accepts(parse(r"(?<!a)b"), "b") is True       # start-of-string passes negative LB
    assert accepts(parse(r"a(?<!a)b"), "ab") is False
    assert accepts(parse(r"x(?<!a)b"), "xb") is True


def test_word_boundary():
    # \b: matches at word/non-word transitions incl. string ends.
    re = parse(r"\bword\b")
    assert accepts(re, "word") is True
    assert not accepts(re, "wordx")
    assert not accepts(re, "xword")
    re2 = parse(r"\b\w+\b")
    assert accepts(re2, "hello")
    assert accepts(re2, "a")
    assert not accepts(re2, "")


@pytest.mark.parametrize("pattern", [
    r"\bword\b", r"\b\w+\b", r"foo\Bbar", r"(?<=a)b", r"(?<!a)b",
    r"\ba", r"a\b", r"\b\d+\b", r"(?<=[A-Z])[a-z]+",
    # Fixed-width multichar — Python supports these too.
    r"ab(?<=ab)c", r"ab(?<!ab)c", r"..(?<=ab)c", r"\w\w(?<=ab)c",
    # Same-width alternation — Python supports.
    r".(?<=a|b)c",
])
def test_lookbehind_matches_python_re(pattern):
    strings = ['', 'word', 'wordx', 'xword', 'foobar', 'foo bar', 'ab', 'xb', 'a', 'Ab', 'Abcd', '123', 'a1', '1a', '_x',
               'abc', 'xbc', 'aac', 'bac', 'ac', 'bc']
    r = parse(pattern)
    for s in strings:
        assert accepts(r, s) == bool(pyre.fullmatch(pattern, s)), f"{pattern!r} on {s!r}"


def test_non_word_boundary():
    # \B matches between two \w or between two non-\w (never at string ends with mixed classes).
    re = parse(r"foo\Bbar")
    assert accepts(re, "foobar")  # 'o' and 'b' both \w → not a boundary → \B matches
    # \B at start-of-string adjacent to \w is NOT a match (start-to-\w is a boundary).
    assert not accepts(parse(r"\Bword"), "word")


def test_cli_show_flattens_lookahead():
    result = runner.invoke(app, [
        'brzozowski', 'show',
        '--matching', r'(?=[a-z]+)(?=.*z.*).{1,4}',
    ])
    assert result.exit_code == 0
    out = result.stdout.strip()
    assert 'z' in out
    assert '&' not in out
    assert '~' not in out
    assert '(?' not in out


def test_cli_derive_debug_shows_ast():
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', 'a', '--debug'],
        input='\n',
    )
    assert result.exit_code == 0
    assert 'OneOf' in result.stdout


@pytest.mark.parametrize("pattern,sample,expected", [
    ("(?i)abc", "abc", True),
    ("(?i)abc", "ABC", True),
    ("(?i)abc", "aBc", True),
    ("(?i)abc", "abd", False),
    ("(?i)[a-c]+", "aBc", True),
    ("(?i)[a-c]+", "aBcD", False),
    ("(?i)[^a]", "A", False),
    ("(?i)[^a]", "b", True),
    ("(?i:abc)def", "ABCdef", True),
    ("(?i:abc)def", "ABCDEF", False),
    ("(?i:abc)def", "abcDEF", False),
    ("(?i)a|b", "A", True),
    ("(?i)a|b", "B", True),
    ("(?i)a|b", "c", False),
])
def test_case_insensitive_flag(pattern, sample, expected):
    assert bool(pyre.fullmatch(pattern, sample)) == expected
    assert accepts(parse(pattern), sample) == expected


def test_cli_generate_partial_matching_contains_substring():
    result = runner.invoke(app, [
        'brzozowski', 'generate',
        '--matching', '[a-z]{3}',
        '--partial-matching', 'b',
        '-N', '5',
    ])
    assert result.exit_code == 0
    for line in [l for l in result.stdout.splitlines() if l]:
        assert pyre.fullmatch(r'[a-z]{3}', line)
        assert 'b' in line


def test_cli_generate_not_partial_matching_excludes_substring():
    result = runner.invoke(app, [
        'brzozowski', 'generate',
        '--matching', '[a-c]{3}',
        '--not-partial-matching', 'b',
        '-N', '5',
    ])
    assert result.exit_code == 0
    for line in [l for l in result.stdout.splitlines() if l]:
        assert pyre.fullmatch(r'[a-c]{3}', line)
        assert 'b' not in line


def test_cli_show_partial_matching_equivalent_to_wrapping():
    result = runner.invoke(app, [
        'brzozowski', 'show',
        '--matching', '[a-c]{1,3}',
        '--partial-matching', 'b',
    ])
    assert result.exit_code == 0
    out = result.stdout.strip()
    from engines.brzozowski.re_ast import accepts as acc
    resolved = parse(out) if out else None
    for s in ['b', 'ab', 'bc', 'abc', 'a', 'c', 'cc', '']:
        py = bool(pyre.fullmatch(r'[a-c]{1,3}', s)) and ('b' in s)
        if resolved is not None:
            assert acc(resolved, s) == py, (s, py, out)


# --- characters outside printable ASCII ------------------------------------

def _flatten(pattern):
    from engines.brzozowski.dfa import build_dfa, dfa_to_regex
    return pretty(dfa_to_regex(*build_dfa(parse(pattern))))


@pytest.mark.parametrize("pattern, expected", [
    (r"\r\n", r"\r\n"),
    (r"a\x00b", r"a\x00b"),
    (r"\r\n\bGET\b", r"\r\nGET"),
    (r"[^\n]", r"[^\n]"),
    (r"é", "é"),
])
def test_show_keeps_non_printable_chars(pattern, expected):
    assert _flatten(pattern) == expected


@pytest.mark.parametrize("pattern", [
    r"\r\n[a-c]*", r"a\s+b", r"[^\r\n]+\r\n", r".*\r\n.*", r"(?i)\r\n\bquit\b", r"\x00[\x01-\x03]*",
])
def test_show_output_is_equivalent_for_non_printable_chars(pattern):
    import re
    flat = re.compile(_flatten(pattern), re.S)
    original = re.compile(pattern, re.S)
    words = ["".join(w) for n in range(5) for w in itertools.product("a \r\n\x00\x02", repeat=n)]
    words += ["\r\nquit", "\r\nQUITa", "a\t\vb"]
    for w in words:
        assert bool(flat.fullmatch(w)) == bool(original.fullmatch(w)), repr(w)


def test_generate_non_printable_chars():
    assert list(generate(parse(r"\r\n"), n=3)) == ["\r\n"]
    assert list(generate(parse(r"a\s"), n=2)) == ["a ", "a\t"]


def test_generate_prefers_printable_chars():
    samples = list(generate(parse(r"[^\n]|\n"), n=96, max_len=1))
    assert "\n" not in samples


def test_dfa_and_session_label_non_printable_chars():
    from typer.testing import CliRunner
    from engines.brzozowski.session import DfaBuilder
    from main import app
    result = CliRunner().invoke(app, ['brzozowski', 'dfa', '--matching', r'\r\n'])
    assert r'0 --\r--> 1' in result.stdout
    b = DfaBuilder(parse(r"\r\n"))
    b.expand_bfs(3)
    assert b.show_merged_pretty() == r"\r\n"


# --- anchors, lazy quantifiers, assertions inside groups --------------------

_WORDS = ["".join(w) for n in range(1, 5) for w in itertools.product("ab-\n", repeat=n)]


@pytest.mark.parametrize("pattern", [
    r"^a", r"a$", r"\Aa\Z", r"a^b", r"a$b", r"(?:^|-)a", r"a(?:$|-)", r"^(?:a|b$)-?",
    r"a*?b", r"a+?-", r"a??b", r"a{1,2}?b",
    r"[\W\d]a", r"[^\Wb]", r"[^\W\d]-", r"(?:a|)b",
    r"(?:a\b)b", r"(?:a\b)-", r"(?:a(?!b))b", r"(?:a(?!b)|b)-", r"(?:a\b-?){2}",
    r"a(?=b$)b", r"a(?!$)-?", r"a(?=\B)b", r"-(?!\b)a",
])
def test_matches_like_python_re(pattern):
    compiled = pyre.compile(pattern, pyre.S)
    full, partial = parse(pattern), parse_partial(pattern)
    for w in _WORDS:
        assert accepts(full, w) == bool(compiled.fullmatch(w)), f"full {w!r}"
        assert accepts(partial, w) == bool(compiled.search(w)), f"partial {w!r}"


def test_partial_matching_checks_trailing_word_boundary():
    from main import app
    args = ['brzozowski', 'generate', '--min-len', '3', '--max-len', '3', '-N', '200']
    out = CliRunner().invoke(app, args + ['--partial-matching', r'\bor\b']).stdout.split('\n')
    assert ' or' in out
    assert not [s for s in out if s.startswith('or') and s[2:].isalnum()]


def test_partition_groups_chars_with_equal_derivatives():
    re = parse(r"(?:[a-c]x|b\d)*")
    alphabet = tuple("abcdx01-")
    groups = partition(re, alphabet)
    assert sorted(c for g in groups for c in g) == sorted(alphabet)
    assert all(len({derive(c, re) for c in g}) == 1 for g in groups)
    assert len(groups) < len(alphabet)


# --- dead-end detection -----------------------------------------------------

def _tight():
    return mk_and([parse(r"[a-z]{8}"), parse(r".*abc.*"), parse(r".*xyz.*")])


def test_liveness_distance_matches_full_dfa():
    from engines.brzozowski.dfa import build_dfa
    from engines.brzozowski.liveness import Liveness
    for re in [_tight(), parse(r"(?:ab|c)*d\b-?"), mk_and([parse(r"[a-c]{1,5}"), parse(r".*\d.*")])]:
        states, transitions, accepting, _ = build_dfa(re)
        expected = {i: 0 for i in accepting}
        for _ in states:
            for src, outs in transitions.items():
                ds = [expected[d] + 1 for d in outs if d in expected]
                if ds and min(ds) < expected.get(src, len(states)):
                    expected[src] = min(ds)
        # Forward and reverse order exercise the cache differently.
        for order in (range(len(states)), reversed(range(len(states)))):
            live = Liveness(re)
            for i in order:
                assert live.distance(states[i]) == expected.get(i)


def test_walking_next_chars_always_reaches_a_match():
    import random
    from engines.brzozowski.derive_session import DeriveSession
    rng = random.Random(0)
    re = _tight()
    s = DeriveSession(re)
    for _ in range(50):
        s.reset()
        while not nullable(s.re):
            chars, _ = rng.choice(s.next_chars())
            assert not s.step(rng.choice(chars))['dead']
        assert accepts(re, s.consumed)


def test_derive_session_dead_before_residual_is_empty():
    from engines.brzozowski.derive_session import DeriveSession
    s = DeriveSession(_tight())
    s.step('q'); s.step('q')
    assert not s.dead
    assert s.step('q')['tag'] == 'DEAD'
    assert s.next_chars() == [] and s.shortest_completion() is None
    s.back()
    assert len(s.shortest_completion()) == 6
    assert accepts(_tight(), s.consumed + s.shortest_completion())


def test_derive_session_unsatisfiable_from_the_start():
    from engines.brzozowski.derive_session import DeriveSession
    s = DeriveSession(mk_and([parse(r"[a-z]+"), parse(r".*\d.*")]))
    assert s.snapshot()['tag'] == 'DEAD'
    s.reset()
    assert s.dead


def test_liveness_finds_matches_outside_ascii():
    from engines.brzozowski.derive_session import DeriveSession
    s = DeriveSession(parse(r"[^\x00-\x7f]"))
    assert not s.dead
    assert s.step('é')['tag'] == 'MATCH'


def test_liveness_treats_unknown_as_alive():
    from engines.brzozowski.liveness import Liveness, SearchLimitExceeded
    live = Liveness(_tight(), max_states=5)
    with pytest.raises(SearchLimitExceeded):
        live.distance(_tight())
    assert not live.is_dead(_tight())
    assert all(left is None for _, left in live.next_chars(_tight()))


def test_cli_derive_next_and_complete():
    result = runner.invoke(
        app,
        ['brzozowski', 'derive', '--matching', '[a-z]{4}', '--matching', '.*xy.*'],
        input='ab\n:next\n:complete\n\n\n',
    )
    assert result.exit_code == 0
    assert 'x  (at least 1 more)' in result.stdout
    assert "'y' [MATCH]" in result.stdout


def test_dead_end_check_can_be_turned_off():
    from engines.brzozowski.derive_session import DeriveSession
    s = DeriveSession(_tight(), check_dead_ends=False)
    for c in 'qqqqqqqq':
        assert s.step(c)['tag'] == 'partial'
    assert s.next_chars() == []
    assert s.step('q')['tag'] == 'DEAD'
    s.reset()
    assert not s.dead and len(s.shortest_completion()) == 8
    out = runner.invoke(
        app,
        ['brzozowski', 'derive', '--no-dead-end-check', '--matching', '[a-z]{4}', '--matching', '.*xy.*'],
        input='abq\n\n\n',
    ).stdout
    assert "'q' [partial]" in out


def test_liveness_does_not_repeat_a_failed_search(monkeypatch):
    from engines.brzozowski.liveness import Liveness
    live = Liveness(_tight(), max_states=5)
    assert not live.is_dead(_tight())
    monkeypatch.setattr(live, 'distance', lambda re: pytest.fail('searched again'))
    assert not live.is_dead(_tight())
