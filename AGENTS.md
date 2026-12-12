# Contributor rules

- This repository contains templates, not customer installations. Never commit credentials or real cluster endpoints.
- Use native Helm dependencies and conditions. No custom deployment CLI or controller.
- Keep operator and stateful instance lifecycles separate. Test recovery, upgrades and deletion safety.
- Pin dependency versions; regenerate real Chart.lock files using Helm and commit them.
- Update chart SemVer, local parent pins, README, schema and tests together.
- No forced upgrades or automatic pruning of persistent services.
