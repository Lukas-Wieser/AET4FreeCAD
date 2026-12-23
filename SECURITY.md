# Security Policy

Please report vulnerabilities privately through GitHub:
**Security > Report a vulnerability** on https://github.com/Lukas-Wieser/Advanced-Engineering-Tools/security/advisories/new

Do not open a public issue for security problems. You will get a reply within a few days.

Only the latest release is supported. The addon makes no network connections and uses no `eval`/`exec`. The only process it starts is FreeCAD itself, when you confirm the restart after an update. So relevant reports are mostly about unsafe handling of document or file content (e.g. NC export, saved documents).
