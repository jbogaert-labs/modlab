# Security policy

## Supported versions

Only the **latest minor release** of ModLab receives security fixes.

## Reporting a vulnerability

Please **do not open a public issue**. Report it privately on GitHub: **Security** → **Report a vulnerability**.

Include the version, the steps to reproduce, the impact and, if you have one, a suggested fix.

- You get an acknowledgement within **5 days** and a status update within **14 days**.
- Fixes are released as a patch version and credited in the changelog, unless you prefer to stay anonymous.
- Please give us reasonable time to fix it before you publish it (coordinated disclosure, at most 90 days).

## Scope

In scope: the code and the official images of ModLab. Out of scope: your own deployment configuration, third-party
dependencies (report those to their own project), social engineering and denial of service.

## Reviews so far

- Version 1.23.0 fixes the findings of a separate AI-assisted security review of 1.22.0.
- Every change is scanned automatically: CodeQL, Semgrep, Trivy, pip-audit and a check for leaked secrets.
- No human third party has audited this project yet.
