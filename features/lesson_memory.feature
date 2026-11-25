# Built via:
#   ace tdd --feature features/lesson_memory.feature \
#           --impl acezero/utils/lesson_memory.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Spec lint (#112): tests/test_lesson_memory.py::
# test_the_default_budget_is_2000_characters pins a prompt that shares its
# header line with this spec's examples but holds different lessons; the
# test and spec agree, nothing to update.
#
# A lesson a reviewer rejected is remembered, so the reflector and curator
# stop relearning it, and the curator can no longer silently delete a
# reviewer's rule.
#
# Today (checked 2026-11-02):
# - Deprecation deletes the bullet (PlaybookManager.remove_bullet), so
#   nothing remembers it was rejected. The same lessons came back build
#   after build and were deprecated each time: "SEARCH/REPLACE replies
#   only" (ctx-02891, ctx-02905, repeating live ctx-02858) and "skip RED
#   when the behaviour is already covered" (ctx-02892, ctx-02903,
#   ctx-02911, contradicting red_guard).
# - Similarity alone cannot catch them all. Against the rule each one
#   repeats or contradicts (sentence-transformer cosine, measured on the
#   curator texts kept in src/**/attempts/*.reflection.json): the 9
#   SEARCH/REPLACE restatements scored 0.36-1.00 (4 at >= 0.75; the live
#   redundancy check's 0.85 caught 1), the 12 skip-RED lessons 0.46-0.73
#   (0 at >= 0.75): they contradict ctx-02904 rather than restate it.
#   Distinct live rules rarely score that high against each other: at most
#   0.2% of pairs per section reach 0.75 (max 0.841).
# - The curator can end a lesson with "[supersedes: ctx-NNNNN]", and
#   apply_delta then deletes that bullet through remove_bullet, with no
#   audit event. ctx-02904, the reviewer's RED contract added by the
#   directive for an earlier commit on 2026-11-01 12:38, vanished that way with no record; the
#   lesson that superseded it was most likely ctx-02911 (skip RED when
#   covered), deprecated later, leaving neither rule.
#
# 1. Pure functions (acezero/utils/lesson_memory.py, stdlib only)
#    A tombstone is a dict {"id", "section", "content", "reason",
#    "embedding"}; "embedding" is a list of floats or None.
#    cosine(a, b) -> float
#      dot(a, b) / (|a| * |b|); 0.0 when either is empty, all zeros, or
#      their lengths differ.
#    tombstone_match(embedding, section, tombstones, threshold) -> dict | None
#      The tombstone in `section` with the highest cosine(embedding,
#      tombstone["embedding"]) that is >= threshold; on a tie, the earliest
#      in the list. Tombstones of other sections, or with embedding None,
#      are skipped. None when embedding is None or nothing qualifies.
#    rejected_lessons_prompt(tombstones, section, max_chars=2000) -> str
#      The curator's reminder of what a reviewer rejected in `section`:
#        "Lessons a reviewer rejected in <section> (do not propose these,
#         or variants of them):"
#      followed by one line per tombstone of that section, newest first
#      (the list is oldest first): "- <content> (rejected: <reason>)",
#      joined with "\n". Lines are added while the whole text stays within
#      max_chars; the first line that would overflow, and every line after
#      it, are left out. "" when the section has no tombstones or not even
#      one line fits.
#
# Hand-written after the build (glue). PlaybookManager, the embedding
# service and the curator cannot be imported in ACE's sandbox.
#   - Tombstones: each playbook JSON gains a top-level "tombstones" list
#     (oldest first; [] when absent). PlaybookManager.deprecate_bullet
#     appends {id, section, content, reason, embedding} of the bullet it
#     removes, before saving. Evictions and supersedes add no tombstone:
#     neither is a reviewer's rejection.
#   - apply_delta(..., honour_tombstones=True): before the redundancy
#     check, a delta whose embedding has tombstone_match(...,
#     settings.tombstone_similarity_threshold, default 0.75) is skipped,
#     with a PATTERN_SUPPRESSED audit event {"section", "content_hash",
#     "tombstone_id", "similarity"}. DirectiveWriter.add passes
#     honour_tombstones=False: a reviewer may re-add a deprecated text
#     (un-curating is a deprecate plus a re-add).
#   - Supersedes: every removal by "[supersedes: ...]" emits
#     PLAYBOOK_BULLET_SUPERSEDED {"bullet_id", "superseded_by"}. A bullet
#     tagged "reviewed" is never superseded (logged, skipped): DirectiveWriter
#     .add tags every bullet it adds "reviewed". Only a directive deprecates
#     it.
#   - The curator's prompt includes rejected_lessons_prompt(tombstones,
#     section) for each section it may write to, so a contradiction, which
#     similarity cannot catch, is in front of the model that proposes it.
#   - Backfill (a one-off script): for each
#     deprecate action in .ace/directives/*.directive.json whose
#     content_hash matches a curator text in src/**/attempts/*.reflection
#     .json or a receipt's recorded content, add a tombstone with the
#     directive's reason and a fresh embedding. Unmatched deprecations are
#     listed, not guessed.
#   - Restore ctx-02904's text by a reviewer directive (tagged "reviewed").
#   - Tests: tests/test_lesson_memory_wiring.py, by hand.
#
# Not here:
# - Blocking a contradiction by machine: only the curator prompt addresses
#   it. A later spec may judge new lessons against tombstones with an LLM.
# - Tombstones for evicted bullets, which were only short of budget.
# - Expiring tombstones.
#
# Testing strategy:
# - tests/test_lesson_memory.py holds every scenario here and imports only
#   acezero.utils.lesson_memory, with one plain from-import. It never imports
#   acezero.playbook, acezero.core or the embedding service.
# - Embeddings are short literal lists (2-3 floats); assert cosine to 3
#   decimal places with round(..., 3).
# - Call the functions with keyword arguments named exactly as above.
# - Assert exact strings and exact dicts.
#
# Import as:
#   from acezero.utils.lesson_memory import cosine, rejected_lessons_prompt, tombstone_match

Feature: Rejected lessons are remembered
  As ACE
  I want lessons a reviewer deprecated kept as tombstones
  So that the reflector and curator stop relearning them, build after build

  Scenario Outline: Cosine similarity of two embeddings
    When cosine is called with a=<a> and b=<b>
    Then the result rounded to 3 places is <result>

    Examples:
      | a          | b          | result |
      | [1.0, 0.0] | [1.0, 0.0] | 1.0    |
      | [1.0, 0.0] | [0.0, 1.0] | 0.0    |
      | [1.0, 1.0] | [1.0, 0.0] | 0.707  |
      | [1.0, 0.0] | [-1.0, 0.0] | -1.0  |
      | []         | []         | 0.0    |
      | [0.0, 0.0] | [1.0, 0.0] | 0.0    |
      | [1.0, 0.0] | [1.0, 0.0, 0.0] | 0.0 |

  Scenario Outline: A new lesson close to a rejected one is matched
    Given tombstones T1 {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]}, T2 {"id": "ctx-2", "section": "s", "content": "b", "reason": "r2", "embedding": [0.8, 0.6]} and T3 {"id": "ctx-3", "section": "other", "content": "c", "reason": "r3", "embedding": [0.0, 1.0]}
    When tombstone_match is called with embedding=<embedding>, section=<section>, tombstones=[T1, T2, T3] and threshold=0.75
    Then the result is <result>

    Examples:
      | embedding  | section | result |
      | [1.0, 0.0] | "s"     | T1     |
      | [0.8, 0.6] | "s"     | T2     |
      | [0.6, 0.8] | "s"     | T2     |
      | [0.0, 1.0] | "s"     | None   |
      | [0.0, 1.0] | "other" | T3     |
      | [1.0, 0.0] | "none"  | None   |
      | None       | "s"     | None   |

  Scenario: A tie goes to the earliest tombstone, and one without an embedding is skipped
    Given tombstones A {"id": "ctx-a", "section": "s", "content": "a", "reason": "r", "embedding": None}, B {"id": "ctx-b", "section": "s", "content": "b", "reason": "r", "embedding": [1.0, 0.0]} and C {"id": "ctx-c", "section": "s", "content": "c", "reason": "r", "embedding": [2.0, 0.0]}
    When tombstone_match is called with embedding=[1.0, 0.0], section="s", tombstones=[A, B, C] and threshold=0.75
    Then the result is B

  Scenario: The curator is reminded of rejected lessons, newest first
    Given tombstones [{"id": "ctx-1", "section": "s", "content": "Old lesson.", "reason": "wrong", "embedding": None}, {"id": "ctx-2", "section": "other", "content": "Elsewhere.", "reason": "x", "embedding": None}, {"id": "ctx-3", "section": "s", "content": "New lesson.", "reason": "repeats ctx-9", "embedding": None}]
    When rejected_lessons_prompt is called with those tombstones and section="s"
    Then the result is "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n- New lesson. (rejected: repeats ctx-9)\n- Old lesson. (rejected: wrong)"

  Scenario Outline: The reminder stays within its budget
    Given the tombstones of "The curator is reminded of rejected lessons, newest first"
    When rejected_lessons_prompt is called with those tombstones, section="s" and max_chars=<max_chars>
    Then the result is <result>

    Examples:
      | max_chars | result |
      | 117       | "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n- New lesson. (rejected: repeats ctx-9)" |
      | 116       | "" |
      | 148       | "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n- New lesson. (rejected: repeats ctx-9)" |
      | 149       | "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n- New lesson. (rejected: repeats ctx-9)\n- Old lesson. (rejected: wrong)" |

  Scenario: No tombstones in the section give no reminder
    When rejected_lessons_prompt is called with tombstones=[] and section="s"
    Then the result is ""
