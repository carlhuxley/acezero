# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""What the generator that reads learned lessons can actually do (#90).

Every Reflector/Curator caller (ace tdd, ace project and the rest) learns
for a code generator that is a single text completion:
WorkerAgent, ModuleArchitect, and ClaudeCliClient (run with --tools "") see
only their prompt. Lessons phrased as actions ("grep the real class first",
"run the tests") are unactionable for it -- seen live in #83, where they
piled up in the playbook while RED kept guessing constructor shapes.
"""

GENERATOR_CAPABILITIES = """\
The code generator that will read these lessons is a single text completion \
with NO tools: it cannot run commands, search or open files, inspect a class, \
or execute tests -- it sees only its prompt (which may include the real \
signatures of the modules involved) and returns code. Phrase every lesson as \
something to write or a rule to follow (e.g. "construct DeltaBullet with \
section= as well as content="), never as an action to take first (e.g. \
"grep the class definition", "run the tests before committing")."""
