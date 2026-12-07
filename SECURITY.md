# Security Policy

## Supported Versions

Security fixes are provided for the latest stable release. Older releases are not maintained separately. Users are encouraged to upgrade to the latest available version.

Reports concerning unreleased code on the `main` branch are also welcome.

## Reporting a Vulnerability

Please report suspected security vulnerabilities privately through [GitHub Private Vulnerability Reporting](https://github.com/sigdev2/treemcp/security/advisories/new).

Do not disclose unresolved vulnerabilities in public issues, pull requests or discussions.

If possible, include:

- The affected TreeMCP version or commit, operating system and installation method.
- A description of the vulnerability and its potential security impact.
- Steps to reproduce the issue, including a minimal MCP request or CLI invocation and test files, where relevant.
- Any relevant diagnostics or suggested mitigation.

Remove credentials, personal information and confidential source code from your report. A minimal synthetic example is preferred.

## Security Model and Scope

TreeMCP is designed as a local, read-only structural code search tool, available through the CLI and MCP over stdio. Its runtime is intended to operate within the configured workspace without executing external programs, making outbound network connections, collecting telemetry or persisting search data.

Security reports are particularly welcome for:

- Unauthorized filesystem access, workspace boundary violations or unintended file modifications.
- Arbitrary code execution, command injection and memory safety issues.
- Unauthorized data disclosure, network activity or persistent storage of source data.
- Denial of service through malformed requests, source files or queries, including bypasses of resource limits.
- Vulnerabilities in runtime dependencies, official release artifacts or the build and release pipeline.

TreeMCP is not an OS-level sandbox. Workspace restrictions and ignore rules do not replace filesystem permissions or process isolation. Run it with least privilege and expose only the files required for analysis. Source data returned to an MCP client may be processed or transmitted according to that client's configuration.

For technical details and known limitations, see the [security documentation](https://github.com/sigdev2/treemcp/blob/main/docs/development/security.md).

## Coordinated Disclosure

Reports are reviewed on a best-effort basis. Response and remediation times depend on severity, complexity and maintainer availability.

Please allow a reasonable opportunity to investigate and address the issue before public disclosure. Confirmed vulnerabilities may be documented through [GitHub Security Advisories](https://github.com/sigdev2/treemcp/security/advisories), with reporter credit where requested.

Thank you for helping improve the security of TreeMCP.
