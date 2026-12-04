# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | yes (latest release only) |

## Reporting a vulnerability

Please **do not** open a public issue for security problems. Report them privately through GitHub's
"Report a vulnerability" feature on the repository's **Security** tab (private vulnerability reporting).
Include the affected version, a description, steps to reproduce and, if possible, a minimal input file that
contains no confidential data.

We aim to acknowledge reports within 7 days, agree on a fix and disclosure timeline with the reporter, and
credit reporters who wish to be named. There is no bug bounty.

## Scope and design

The toolkit treats every input as untrusted:

- IFC files: size limit (default 256 MB), STEP header check before parsing, schema allow-list.
- IFC-ZIP archives: read in memory only (never extracted); exactly one `.ifc` entry; limits on entries, uncompressed
  size and compression ratio; the contained file passes the same checks as a plain IFC file.
- BCF archives: read in memory only (never extracted), limits on entries, entry size, total size and compression
  ratio; XML with DTD or entity declarations and non-UTF-8 XML are refused.
- Asset manifests: relative paths only, `..`, absolute paths and symbolic links refused.
- CSV output: cells that a spreadsheet could evaluate as formulas are prefixed with an apostrophe.
- Configuration and mapping files: size-limited, validated, unknown keys rejected.

Known limitations: very large or adversarial IFC files can still consume significant memory and CPU in the
underlying parser (IfcOpenShell). Run the toolkit on untrusted files in a resource-limited environment.

This project has not undergone an independent security audit.
