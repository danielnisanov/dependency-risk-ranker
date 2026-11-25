# Dependency Risk Ranker

Sources of truth. Read them instead of repeating them here:
- `README.md`: assignment requirements and workflow
- `RISK_MODEL.md`: definitions of the risk model
- `NOTES.md`: decisions and open questions
- `config/target.json`: target environment

## Working rules
- Work in small steps and stop after each one for review.
- Do not change the risk model, choose a score formula or pick weights without my approval.
- Commit to `main` only, and never commit or push without my approval.
- Scoring must not depend on the local machine, the network or today's date.
- Test the logic. Keep code and documents short, simple and in English.
- At the end of each stage, update the existing documents: decisions and reasons, alternatives, measurements,
  checks, limits and mistakes. Do not add Markdown files.
- Attribute contributions accurately. If unsure, ask. Never invent AI mistakes.
