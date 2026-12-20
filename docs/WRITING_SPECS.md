# Writing specs that build well

The spec decides whether an `ace tdd` build succeeds more often than the
model does. RED writes its test only from what the spec says, and GREEN
does the least it can to pass that test. Anything the spec leaves vague,
the model fills in with a guess. The advice below comes from builds that
failed because of the spec, not the model.

For the basics (file names, one scenario per cycle, building several
features) see [Getting started, section 3](GETTING_STARTED.md#3-writing-feature-files-that-build-well).

## One scenario, one behaviour, exact values

**One scenario = one TDD cycle.** Keep each scenario to one observable
behaviour, and give the expected result exactly:

- `Then the result is "hi-there"` builds far more reliably than
  `Then the output is correct`.
- Quote expected text as a literal. "Then the error is the validator's
  message" leaves RED to guess which message, and it may guess wrong.
  Write `Then the error starts with "invalid currency code"`.
- When a scenario checks counts or several fields, make the values
  different (3 retries, 1 cycle), so a test that reads the wrong field
  can't pass by accident.
- Compare the fields you care about, not whole objects. Whole-object
  equality also checks incidental fields you never meant to fix.
- Measure limits (sizes, timings) from a prototype, don't estimate them,
  or leave a margin.

## Say what the code must do, not a stand-in for it

The model takes the cheapest path through whatever check you write. Asked
for a password hash that "takes at least 0.1 s", one build produced a busy
loop. Asked for "PBKDF2-HMAC-SHA256 with 600,000 iterations, checked against
`hashlib`", it produced the real thing. State the requirement itself.

Equally, describe *what* the code does, not *how*. An implementation hint
("build the string with `str.format`") can steer GREEN into a worse
approach than the one it would have found. Give the exact output and leave
the method to the build.

## Name the real API in a header comment

RED can't browse your code. When a feature has to use existing classes or
functions, write their import paths and required fields at the top of the
file. ACEZero also pulls the real signatures of modules the feature names
(and of the target/`--edit` files) into the prompt, but saying it
explicitly helps most:

```gherkin
# Real collaborators (import them by full path):
#   from acezero.agents.language_pod import PhaseResult, PodSpec
# PhaseResult(passed: bool, output: str, error: str | None = None) -- passed and output are REQUIRED
Feature: ...
```

- **Use an existing function? Write its import line.** Naming it in prose
  ("use the parser from `src/parse.py`") isn't enough: GREEN may write its
  own, weaker copy inside the new module.
- **Check every claim against your code** before you write it. Quote the
  current strings and signatures from the source, not from memory.

## Describe every stand-in the tests need

When a test needs a fake (a stub client, a mock, a test double), say in the
scenario what it returns, including on the failing path ("raises
`TimeoutError` before recording anything"). Unstated fakes get invented,
and then the code bends to fit the invention. Restate the fake in each
scenario that uses it; "Given the same setup as above" doesn't reach RED.

## Pin what must not change

For each way a build might wander beyond its job, add an "unchanged"
scenario: `Then a reply with no JSON still fails with "no JSON found"`. A
prose note saying "don't change X" is much weaker than a test that fails if
X changes.

When a scenario changes a message or other text, search your existing tests
and features for the old text, including `in` / `not in` checks. `ace tdd`
refuses a build whose spec changes text an existing test pins with `==`
(override with `--allow-pinned-text`); other kinds of check it can't see.

## Claims need their behaviour

A scenario that checks documentation or wording ("the docstring says the
sandbox is the default") can pass even when the scenario that makes it true
failed. Then the code claims something it doesn't do. Have the claim
scenario check the behaviour too, or treat any `Incomplete` build's passed
claim scenarios with suspicion.

## Rules: making sure every requirement gets a test

For a spec with several requirements, list them as rules in the header,
each marked `[R<number>]`, and tag every scenario with the rules it covers:

```gherkin
# [R1] slugify lowercases the title and joins words with "-".
# [R2] Punctuation is removed, not replaced.
#      A rule's text can wrap onto indented lines like this one.

Feature: Slugify

  @rule-R1
  Scenario: Lowercases and joins words with hyphens
    ...
```

`ace tdd` refuses a spec with a rule that no scenario covers
(`--allow-uncovered-rules` overrides it), and gives GREEN the text of the
rules each scenario is tagged with, so the code is written to the rule and
not only to the scenario's example. With `cognitive_trace: true`, GREEN
must also restate each of those rules, by id, before its code. Two things
to watch:

- Rule ids are `R` followed by digits only. `[R6a]` and `@rule-R6a` are
  silently ignored.
- Only a rule may start a header comment line with `[R<number>]`. A
  wrapped line of other text that happens to start that way is read as a
  rule, and can stop the build with "rule R2 is stated twice".
