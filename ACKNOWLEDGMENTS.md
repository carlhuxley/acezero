# Acknowledgments

## Research foundations

### Agentic Context Engineering

ACEZero's learning loop (a generator whose failures a Reflector diagnoses
and a Curator turns into incremental updates to a playbook of rules) follows
the approach described in:

> Zhang et al., **Agentic Context Engineering: Evolving Contexts for
> Self-Improving Language Models**, arXiv:2510.04618, October 2025.
> https://arxiv.org/abs/2510.04618

ACEZero applies it to test-driven code generation: every lesson comes from a
build whose result was decided by tests in a sandbox, and lessons learned
from your own fixes enter the playbook only through a directive a person has
reviewed.

### Test-driven and behaviour-driven development

- Beck, K. (2002). *Test-Driven Development: By Example*. Addison-Wesley.
  The RED, GREEN, REFACTOR cycle every build runs.
- North, D. (2006). *Introducing BDD*. https://dannorth.net/introducing-bdd/
  Behaviour-driven development and the Gherkin specs ACEZero builds from.
- Farley, D., and Humble, J. (2010). *Continuous Delivery*. Addison-Wesley;
  and Farley's work on acceptance-test-driven development, which shaped
  mapping Gherkin scenarios to tests.

## Open-source projects

ACEZero builds on Python, Pydantic, SQLAlchemy, PyYAML, httpx, NumPy,
pytest and Podman; optionally on Textual (the dashboard), PyBullet (the
simulation pod) and sentence-transformers (semantic retrieval).

## AI collaboration

Much of ACEZero was written with AI assistance, chiefly Claude Code, and
parts of it were built by ACE itself from the Gherkin specs in `features/`.
Requirements, architecture and review are human; every change was reviewed
and tested before it was merged.

## Citing ACEZero

```bibtex
@software{acezero,
  title  = {ACEZero: zero-trust agentic test-driven development},
  author = {Huxley, Carl},
  year   = {2026},
  url    = {https://github.com/carlhuxley/acezero}
}
```

Please also cite the Agentic Context Engineering paper above.

## Licence

ACEZero is licensed under the Apache License 2.0; see [LICENSE](LICENSE) and
[NOTICE](NOTICE).
