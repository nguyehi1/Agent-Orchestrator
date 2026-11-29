---
name: threat-model
description: Run a lightweight STRIDE-style threat model over a system. Use when reviewing a design for security risk.
---

# Threat model (lightweight STRIDE)

1. **Assets**: what must be protected (credentials, personal data, funds, integrity of records, availability).
2. **Trust boundaries**: where data or control crosses between user, client, services, third parties, admins.
3. **Walk each boundary** and ask the STRIDE question:
   - Spoofing: can someone pretend to be another user, service or admin?
   - Tampering: can data or code be altered in transit or at rest?
   - Repudiation: can an actor deny an action? Is there an audit trail?
   - Information disclosure: what leaks, to whom, via logs, errors, APIs, backups?
   - Denial of service: what is cheap for an attacker to exhaust?
   - Elevation of privilege: how could a user reach admin or another tenant's data?
4. **Rate** each threat: likelihood and impact (L/M/H). Prioritize high-high.
5. **Mitigate**: name a concrete control (authn/authz check, rate limit, encryption, validation, secret storage, logging). A threat with no control is a finding.
6. Record as findings with id, severity, component, issue, fix, status.

Check always: authorization on every object access (IDOR), secrets out of source control, dependency
risk, injection, file upload handling, and abuse of any money- or messaging-related feature.
