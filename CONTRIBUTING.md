# Contributing to TreeMCP

Start with the [developer guide](docs/development/README.md) and
[community guidelines](CODE_OF_CONDUCT.md). Report suspected vulnerabilities
[privately](SECURITY.md).

## Report a problem

Search [existing issues](https://github.com/sigdev2/treemcp/issues) first.
Include the TreeMCP version, OS, client, a minimal synthetic project,
one request and the expected and observed behavior. Remove personal paths,
private code, credentials and model transcripts.

## Submit a pull request

1. Branch from `dev` and target `dev`. Keep each change focused.
2. [Build from source](docs/development/build.md) and reproduce the problem.
   Add a regression test or a small example for new behavior.
3. Follow the [C++ conventions](docs/development/style.md). Run the relevant
   [tests](docs/development/testing.md). For a tool change check both MCP and CLI.
4. Update user instructions when behavior changes. Record non-obvious trade-offs
   in the [architecture guide](docs/development/architecture.md). Write in English.
5. Describe the user-visible effect, checks performed and any remaining gaps.
   Keep private reports and local settings out of the diff.

For dependency updates follow the [audit procedure](docs/development/dependencies.md).
For README changes [preview the site](docs/development/publication.md#github-pages).
