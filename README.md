# Regrets

Use Z3 or Brzozowski derivatives to generate strings that match multiple regex!

> The plural of `regex` is `regrets`

![To generate #1 albums, 'jay --help' recommends the -z flag.](https://imgs.xkcd.com/comics/perl_problems.png)

**WARNING**: `regrets` is still in development! If you have any feedback or suggestions to improve it, [let me know](https://github.com/AvalZ/regrets/discussions/new?category=feedback)!

## Setup

To use `regrets`, you need to

 - Clone this repository
 - Install [Poetry](https://python-poetry.org/docs/#installation)
 - Run `poetry install` to install all dependencies
 - Run `regrets` via `poetry run regrets` (or `poetry run python main.py`)

## How to use

`regrets` ships two engines as subcommands:

 - `z3` — SMT-based, supports partial matching
 - `brzozowski` — derivative-based, fast, also exposes the DFA and step-through derivation

Run `--help` on any subcommand to see its options.

### Z3

Generate strings that match a regex:

```
$ python main.py z3 generate --matching "[A-Za-z0-9]{3,10}"

AnP
```

Multiple `--matching` intersect:

```
$ python main.py z3 generate --matching "[A-Za-z0-9]{3,10}" --matching "abcd[0-9]+"

abcd4
```

Add `--not-matching` to exclude full matches, or `--not-partial-matching` to exclude substrings:

```
$ python main.py z3 generate --matching "[A-Za-z0-9]{3,10}" --not-partial-matching "[a-z]"

0KX
```

### Brzozowski

Same generation style:

```
$ python main.py brzozowski generate --matching "[a-z]+z.*" -N 3 --max-len 4

az
bz
cz
```

Strings come out shortest first, and always the same ones. `--random` picks varied ones instead, and `--seed` makes a random run repeatable:

```
$ python main.py brzozowski generate --matching "(GET|POST) /[a-z]{3,8}" -N 3 --seed 1

GET /pumdmywx
GET /mvgx
GET /vhyjnrdx
```

`.` also matches newlines, so random strings can contain them.

Plus a few extras only this engine offers:

`show` flattens intersections and complements into a single regex (no more `&` / `~`):

```
$ python main.py brzozowski show --matching "[a-z]+" --matching ".*z.*"

([a-y]*)z([a-z]*)
```

`dfa` prints the derivative DFA:

```
$ python main.py brzozowski dfa --matching "abc"

States (4):
  0 [start]: abc
  1: bc
  2: c
  3 [accept]: ε
Transitions:
  0 --a--> 1
  1 --b--> 2
  2 --c--> 3
```

`dfa --minimize` merges the states that match the same strings and drops those that cannot reach a match. `show` always does.

`derive` steps through one character at a time, showing the residual regex:

```
$ python main.py brzozowski derive --matching "abc"

start [partial]: abc
> ab
  'a' [partial]: bc
  'b' [partial]: c
ab> c
  'c' [MATCH]: ε
```

Full vs partial matching — `--matching` is anchored (the whole string must match the regex); `--partial-matching` only requires the string to *contain* a match (equivalent to wrapping with `.*...*`):

```
$ python main.py brzozowski generate --matching "[a-z]{3}" --partial-matching "b" -N 3

aba
abb
abc
```

`--not-partial-matching` excludes strings that contain the pattern anywhere. `--partial-matching-file` / `--not-partial-matching-file` take patterns-per-line files like their full-match counterparts.

### PCRE constructs

The Brzozowski engine accepts a subset of PCRE:

 - `^`, `$`, `\A`, `\Z` — anchors (not in multiline mode)
 - `*?`, `+?`, `??`, `{m,n}?` — lazy quantifiers, which match the same strings as the greedy ones
 - `(?=X)` / `(?!X)` — lookaheads (the rest of the regex is AND'd / NOT'd with `X`)
 - `(?<=x)` / `(?<!x)` — lookbehinds, fixed-width 1 (single char or character class)
 - `\b` / `\B` — word boundary / non-boundary
 - `(?i)` / `(?i:...)` — case-insensitive mode (global at the start of the pattern, or scoped to a group)

`show` flattens these like any other regex:

```
$ python main.py brzozowski show --matching "\bword\b"

word
```

### Pattern files

Pass many regex at once with `--matching-file` / `--not-matching-file` (one regex per line, `#` comments and blank lines ignored):

```
$ cat patterns.txt
# must be lowercase
[a-z].*
# must contain a digit
.*\d.*

$ python main.py brzozowski generate --matching-file patterns.txt -N 3 --min-len 2 --max-len 4

a0
a1
a2
```

### Python API

The Brzozowski engine can also be used from Python:

```python
import regrets

r = regrets.intersect("[a-z]{5}", regrets.from_string("ab", partial=True))
r.sample(3, seed=1)     # ['abyop', 'abnty', 'jabau']
r.generate(2)           # ['aaaab', 'aaaba']
r.matches("xxabx")      # True

regrets.intersect("a*b*", r"\w{3}").to_string()   # 'a{2}[ab]|(ab|b{2})b'
regrets.negate("a?").to_string()                  # '[^a].*|a.+'
regrets.intersect("[a-z]", "[0-9]").is_empty()    # True
```

`intersect` and `negate` take patterns or the objects these functions return. `to_string` gives a regex without intersections, complements or lookarounds, to use with `re.fullmatch` and `re.DOTALL`.

## Current Limitations

 - The Brzozowski engine handles lookaheads, variable-width lookbehinds, word boundaries, and the `(?i)` case-insensitive flag — other inline modifiers, possessive quantifiers, backreferences, and lookaheads or `\b` inside an unbounded repeat (e.g. `(a\b)*`) are not supported yet
 - The Z3 [regex parser](engines/z3/parser.py) (credits to [Andrew Helwer](https://ahelwer.ca/post/2022-01-19-z3-rbac/) for the original code) does not support all regex constructs *at the moment* (e.g., lazy quantifiers such as `*?`, `+?`, and `??`). PRs are welcome!
 - Z3 is very powerful, but it can sometimes be VERY (and I mean VERY) slow if the regex is very complex. Be patient :D
 - Multiple runs of the Z3 engine with the same parameters will yield the same results. This is due to the deterministic nature of Z3. If you want different results, run it with a high `-N` parameter, or use `brzozowski generate --random`

## How to Contribute

PRs for missing features and overcoming limitations are always welcome!

But also, any [feedback](https://github.com/AvalZ/regrets/discussions/new?category=feedback) regarding usability or performance of `regrets` would be great!

Also, if you're using (and possibly enjoying) `regrets` in your projects, [let me know your use case](https://github.com/AvalZ/regrets/discussions/new?category=show-and-tell)!
