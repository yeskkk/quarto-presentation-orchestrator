# Fixed five-channel, three-round review protocol

This is a global rule for every task in this project.

## Channels

- `language`: student-visible language, titles, terminology, local coherence, and production-language leakage.
- `domain_accuracy`: definitions, conditions, reasoning, computations, factual claims, units, examples, diagrams, and conclusion boundaries. The domain guide is task-sensitive rather than mathematics-only.
- `layout`: QMD, HTML DOM, computed styles, element bounds, overflow, resources, console behavior, Reveal behavior, and PDF object/text data. Screenshots, rasterized slide pages, contact sheets, and model vision are forbidden.
- `pedagogy`: dependencies, explanatory order, examples, conceptual chains, self-containment, and alignment with the confirmed outline and references.
- `audience`: motivation, cognitive load, assumed knowledge, accessibility of examples, participation, and intended gains.

## Rounds

1. **Initial:** all five channels read the same full-deck request. New findings are allowed.
2. **Incremental:** each original channel checks only its findings, the author response, changed sections, and direct dependencies. New finding IDs are forbidden.
3. **Final:** all five channels again read the full candidate. New findings are allowed.

After the final aggregate, the deck integrator performs a terminal revision. The release coordinator then verifies evidence and mechanical output only. It must not invent new substantive findings or initiate a fourth review round.

## Structured findings

Every finding has a stable channel-prefixed ID, location, issue, learner impact, acceptance criteria, and verification method. Incremental reports use `resolved`, `still-open`, `withdrawn`, or `insisted`. The review coordinator maintains the task finding registry and escalates only genuine disputes.
