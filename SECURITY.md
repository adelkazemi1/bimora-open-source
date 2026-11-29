# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.3.x | yes, once released (latest release only) |
| 0.1.x – 0.2.x | yes until 0.3.0 is released |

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
- Configuration and mapping files: size-limited, validated, unknown keys rejected; YAML is read with
  `yaml.safe_load` (no Python object construction); profile `extends` chains are depth-limited.
- IDS files (v0.3.0): size limit (10 MB), UTF-8 XML only, DOCTYPE / ENTITY declarations refused before parsing;
  validated against the IDS 1.0 XML schema by ifctester.
- STEP references (v0.3.0): `#id` references to undefined instances are detected by a bounded text scan, and
  relationship attributes are checked against the schema's declared entity types.
- BCF export (v0.3.0): text is cleaned of characters XML does not allow and escaped by the XML writer; archives are
  written in memory with a topic limit; no camera or snapshot data is invented.
- HTML reports (v0.3.0): self-contained, all model text HTML-escaped, embedded data JSON-escaped, and a
  Content-Security-Policy that forbids network access.
- Geometry diagnostics (v0.3.0): bounded by an element limit and a time budget checked between elements.

Known limitations: very large or adversarial IFC files can still consume significant memory and CPU in the
underlying parser (IfcOpenShell). Run the toolkit on untrusted files in a resource-limited environment.

This project has not undergone an independent security audit.
