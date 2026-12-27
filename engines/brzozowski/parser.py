import sre_constants
import sre_parse

from engines.brzozowski.re_ast import (
    Re, OneOf, CharClass, EPS, ALL_GOOD,
    mk_cat, mk_or, mk_kleene, mk_and, mk_not, mk_lookbehind,
)


_DIGIT = frozenset(chr(c) for c in range(ord('0'), ord('9') + 1))
_WORD = (
    frozenset(chr(c) for c in range(ord('a'), ord('z') + 1))
    | frozenset(chr(c) for c in range(ord('A'), ord('Z') + 1))
    | _DIGIT
    | frozenset({'_'})
)
_SPACE = frozenset({' ', '\t', '\n', '\r', '\f', '\v'})


def _fold(chars: frozenset, flags: int) -> frozenset:
    if not (flags & sre_constants.SRE_FLAG_IGNORECASE):
        return chars
    out = set(chars)
    for c in chars:
        out.add(c.lower())
        out.add(c.upper())
    return frozenset(out)


def _category(node_value) -> Re:
    sc = sre_constants
    if node_value == sc.CATEGORY_DIGIT:
        return OneOf(CharClass(_DIGIT, negated=False))
    if node_value == sc.CATEGORY_NOT_DIGIT:
        return OneOf(CharClass(_DIGIT, negated=True))
    if node_value == sc.CATEGORY_SPACE:
        return OneOf(CharClass(_SPACE, negated=False))
    if node_value == sc.CATEGORY_NOT_SPACE:
        return OneOf(CharClass(_SPACE, negated=True))
    if node_value == sc.CATEGORY_WORD:
        return OneOf(CharClass(_WORD, negated=False))
    if node_value == sc.CATEGORY_NOT_WORD:
        return OneOf(CharClass(_WORD, negated=True))
    raise NotImplementedError(f'category {node_value} not implemented')


def _union_class(items, flags: int) -> CharClass:
    pos, neg = set(), None  # language = pos | complement(neg)
    for node_type, node_value in items:
        if node_type == sre_constants.LITERAL:
            pos.add(chr(node_value))
        elif node_type == sre_constants.RANGE:
            pos.update(chr(c) for c in range(node_value[0], node_value[1] + 1))
        elif node_type == sre_constants.CATEGORY:
            cc = _category(node_value).cc
            if cc.negated:
                neg = set(cc.chars) if neg is None else neg & cc.chars
            else:
                pos.update(cc.chars)
        else:
            raise NotImplementedError(f'unsupported [...] item: {node_type}')
    pos = _fold(frozenset(pos), flags)
    if neg is None:
        return CharClass(pos, negated=False)
    return CharClass(frozenset(neg) - pos, negated=True)


def _construct_to_re(node, flags: int) -> Re:
    sc = sre_constants
    node_type, node_value = node
    if node_type == _BUILT:
        return node_value
    if node_type == sc.LITERAL:
        return OneOf(CharClass(_fold(frozenset({chr(node_value)}), flags), negated=False))
    if node_type == sc.NOT_LITERAL:
        return OneOf(CharClass(_fold(frozenset({chr(node_value)}), flags), negated=True))
    if node_type == sc.SUBPATTERN:
        _, add_flags, del_flags, value = node_value
        sub_flags = (flags | add_flags) & ~del_flags
        return regex_to_re(value, sub_flags)
    if node_type == sc.ANY:
        return OneOf(CharClass(frozenset(), negated=True))
    if node_type in (sc.MAX_REPEAT, sc.MIN_REPEAT):
        low, high, value = node_value
        inner = regex_to_re(value, flags)
        if (low, high) == (0, sc.MAXREPEAT):
            return mk_kleene(inner)
        if (low, high) == (1, sc.MAXREPEAT):
            return mk_cat([inner, mk_kleene(inner)])
        if (low, high) == (0, 1):
            return mk_or([EPS, inner])
        if high == sc.MAXREPEAT:
            return mk_cat([inner] * low + [mk_kleene(inner)])
        required = [inner] * low
        optional = [mk_or([EPS, inner])] * (high - low)
        return mk_cat(required + optional)
    if node_type == sc.IN:
        # \d/\D/\w/\W/\s/\S parse as IN containing a single CATEGORY — preserve its negation.
        if len(node_value) == 1 and node_value[0][0] == sc.CATEGORY:
            return _category(node_value[0][1])
        first_subnode_type, _ = node_value[0]
        if first_subnode_type == sc.NEGATE:
            cc = _union_class(node_value[1:], flags)
            return OneOf(CharClass(cc.chars, negated=not cc.negated))
        return OneOf(_union_class(node_value, flags))
    if node_type == sc.BRANCH:
        _, value = node_value
        return mk_or([regex_to_re(v, flags) for v in value])
    if node_type == sc.RANGE:
        low, high = node_value
        return OneOf(CharClass(_fold(frozenset(chr(c) for c in range(low, high + 1)), flags), negated=False))
    if node_type == sc.CATEGORY:
        return _category(node_value)
    raise NotImplementedError(f'regex construct {node} not implemented')


_WORD_CLASS = CharClass(_WORD, negated=False)


def _boundary(suffix: Re, negated: bool) -> Re:
    """Encode \\b (negated=False) or \\B (negated=True) at a position whose remaining regex is `suffix`.
    \\b = (?<=\\w)(?!\\w) | (?=\\w)(?<!\\w). Each alternative has a LookBehind plus a
    suffix-shape constraint: "suffix starts with \\w" is `\\w·.*`; its negation handles end-of-input."""
    word_prefix = mk_cat([OneOf(_WORD_CLASS), ALL_GOOD])
    starts_word = mk_and([suffix, word_prefix])
    starts_non_word = mk_and([suffix, mk_not(word_prefix)])
    alt_after_word = mk_cat([mk_lookbehind(OneOf(_WORD_CLASS), negated=False), starts_non_word])
    alt_before_word = mk_cat([mk_lookbehind(OneOf(_WORD_CLASS), negated=True), starts_word])
    if negated:
        # \B: either both sides word, or both sides non-word.
        alt_in_word = mk_cat([mk_lookbehind(OneOf(_WORD_CLASS), negated=False), starts_word])
        alt_between_non = mk_cat([mk_lookbehind(OneOf(_WORD_CLASS), negated=True), starts_non_word])
        return mk_or([alt_in_word, alt_between_non])
    return mk_or([alt_after_word, alt_before_word])


def regex_to_re(parsed: sre_parse.SubPattern, flags: int = 0) -> Re:
    return _build_seq(list(parsed.data), flags)


_BUILT = 'BUILT'  # tags an already translated Re inside a list of sre_parse items
_ANY = OneOf(CharClass(frozenset(), negated=True))
_NEWLINE = OneOf(CharClass(frozenset({'\n'}), negated=False))
_MAX_UNROLL = 4  # largest repeat of a group with a forward assertion that is unrolled


def _nested(node):
    """Item lists directly inside a group, alternation or repeat."""
    sc = sre_constants
    node_type, node_value = node
    if node_type == sc.SUBPATTERN:
        return [node_value[3]]
    if node_type == sc.BRANCH:
        return node_value[1]
    if node_type in (sc.MAX_REPEAT, sc.MIN_REPEAT):
        return [node_value[2]]
    return []


def _looks_ahead(items) -> bool:
    """True if `items` contain a lookahead, \\b, \\B or $, whose meaning depends on what follows."""
    sc = sre_constants
    return any(
        (t == sc.AT and v not in (sc.AT_BEGINNING, sc.AT_BEGINNING_STRING))
        or (t in (sc.ASSERT, sc.ASSERT_NOT) and v[0] == 1)
        or any(_looks_ahead(sub) for sub in _nested((t, v)))
        for t, v in items
    )


def _has_assertion(items) -> bool:
    sc = sre_constants
    return any(
        t in (sc.AT, sc.ASSERT, sc.ASSERT_NOT) or any(_has_assertion(sub) for sub in _nested((t, v)))
        for t, v in items
    )


def _build_seq(items, flags: int) -> Re:
    sc = sre_constants
    prefix = []
    i = 0
    while i < len(items):
        node_type, node_value = items[i]
        if node_type == sc.AT:
            if node_value == sc.AT_BOUNDARY or node_value == sc.AT_NON_BOUNDARY:
                suffix = _build_seq(items[i + 1:], flags)
                prefix.append(_boundary(suffix, negated=(node_value == sc.AT_NON_BOUNDARY)))
                return prefix[0] if len(prefix) == 1 else mk_cat(prefix)
            if flags & sc.SRE_FLAG_MULTILINE and node_value in (sc.AT_BEGINNING, sc.AT_END):
                raise NotImplementedError('^ and $ in multiline mode not implemented')
            if node_value in (sc.AT_BEGINNING, sc.AT_BEGINNING_STRING):
                # Start of input: no character precedes this position.
                prefix.append(mk_lookbehind(_ANY, negated=True))
                i += 1
                continue
            if node_value in (sc.AT_END, sc.AT_END_STRING):
                # `$` also matches right before a final newline, \Z does not.
                end = mk_or([EPS, _NEWLINE]) if node_value == sc.AT_END else EPS
                return mk_cat(prefix + [mk_and([_build_seq(items[i + 1:], flags), end])])
            raise NotImplementedError(f'regex anchor {node_value} not implemented')
        if node_type in (sc.ASSERT, sc.ASSERT_NOT):
            lookahead_constraints = []
            while i < len(items) and items[i][0] in (sc.ASSERT, sc.ASSERT_NOT):
                a_type, (direction, sub) = items[i]
                if direction == 1:
                    # (?=X) asserts that X matches a prefix of the rest: `X.*`.
                    constraint = _build_seq(list(sub) + [(_BUILT, ALL_GOOD)], flags)
                    lookahead_constraints.append(mk_not(constraint) if a_type == sc.ASSERT_NOT else constraint)
                elif direction == -1:
                    if _has_assertion(sub):
                        raise NotImplementedError('assertion inside a lookbehind')
                    prefix.append(mk_lookbehind(regex_to_re(sub, flags), negated=(a_type == sc.ASSERT_NOT)))
                else:
                    raise NotImplementedError(f'assertion direction {direction}')
                i += 1
            if lookahead_constraints:
                suffix = _build_seq(items[i:], flags)
                constrained = mk_and([suffix] + lookahead_constraints)
                prefix.append(constrained)
                return prefix[0] if len(prefix) == 1 else mk_cat(prefix)
            continue
        if _looks_ahead([items[i]]):
            # The assertion constrains what follows the group, so translate the rest
            # of the sequence first and append it to the contents of the group.
            rest = [(_BUILT, _build_seq(items[i + 1:], flags))]
            if node_type == sc.SUBPATTERN:
                _, add_flags, del_flags, sub = node_value
                return mk_cat(prefix + [_build_seq(list(sub) + rest, (flags | add_flags) & ~del_flags)])
            if node_type == sc.BRANCH:
                return mk_cat(prefix + [mk_or([_build_seq(list(b) + rest, flags) for b in node_value[1]])])
            low, high, sub = node_value
            if high == sc.MAXREPEAT or high > _MAX_UNROLL:
                raise NotImplementedError('forward assertion inside a long or unbounded repeat')
            return mk_cat(prefix + [mk_or([_build_seq(list(sub) * k + rest, flags) for k in range(low, high + 1)])])
        prefix.append(_construct_to_re(items[i], flags))
        i += 1
    if not prefix:
        return EPS
    return prefix[0] if len(prefix) == 1 else mk_cat(prefix)


def _parse_pattern(pattern: str) -> sre_parse.SubPattern:
    parsed = sre_parse.parse(pattern)
    if not parsed.data:
        raise ValueError('regex is empty')
    return parsed


def parse(pattern: str) -> Re:
    parsed = _parse_pattern(pattern)
    return regex_to_re(parsed, parsed.state.flags)


def parse_partial(pattern: str) -> Re:
    """`.*pattern.*`, built so that a trailing \\b, $ or lookahead sees what follows the match."""
    parsed = _parse_pattern(pattern)
    group = (sre_constants.SUBPATTERN, (None, 0, 0, parsed))
    return _build_seq([(_BUILT, ALL_GOOD), group, (_BUILT, ALL_GOOD)], parsed.state.flags)
