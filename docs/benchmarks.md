# Performance benchmarks

Measured with `scripts/benchmark.py`, which generates synthetic, fictional IFC4 models (walls with a property set, a
quantity set, a material and a classification, 500 walls per storey) so the benchmark needs no third-party data and
can be rerun by anyone. Each operation runs in its own fresh process; the times are wall-clock seconds of a single
run and vary by a few percent between runs. Raw results: `benchmarks/results-v0.3.0-windows-py312.json`.

```text
python scripts/benchmark.py --json results.json
```

## Machine

Windows 11 (build 26300), Intel x86-64 (family 6 model 191), 16 logical CPUs, 31.7 GiB RAM, Python 3.12.10,
IfcOpenShell 0.9.0.post1, bimora-open-source 0.3.0. Results on other machines will differ.

## Results

| Operation | 1 000 elements (0.71 MB) | 5 000 elements (3.63 MB) | 10 000 elements (7.29 MB) |
| --- | --- | --- | --- |
| load + extract (with reference scan) | 0.36 s · 60 MiB | 1.81 s · 96 MiB | 3.75 s · 148 MiB |
| load + extract, `check_references=False` | 0.33 s · 59 MiB | 1.64 s · 91 MiB | 3.41 s · 130 MiB |
| load + extract + schema check | 1.09 s · 60 MiB | 5.03 s · 98 MiB | 10.39 s · 148 MiB |
| validate, profile `general` (model already loaded) | 0.007 s | 0.027 s | 0.054 s |
| completeness, profile `architecture` | 0.023 s | 0.13 s | 0.25 s |
| compare (includes loading the second revision) | 0.36 s · 67 MiB | 1.83 s · 132 MiB | 3.67 s · 212 MiB |
| validate + HTML report rendering | 0.008 s | 0.035 s | 0.070 s |
| federate 3 copies, serial | 1.07 s · 73 MiB | 5.45 s · 162 MiB | 12.94 s · 270 MiB |
| federate 3 copies, `--jobs 3` | 1.15 s | 2.89 s | 5.31 s |

Memory is the peak resident set size of the measuring process. For `--jobs 3` that is the parent process only; each
worker process additionally holds one model (about the memory of a single load).

Geometry diagnostics: 2 000 walls with box geometry (2.5 MB file) in **2.18 s**, peak 70 MiB.

## What the numbers show

* **Loading dominates.** Parsing with IfcOpenShell and extracting the metadata take almost all the time; the quality
  rules, completeness and report rendering add milliseconds once a model is loaded. The CLI therefore loads each file
  once and reuses the parsed model for IDS and geometry checks in the same command.
* **Reference scan:** scanning the STEP text for undefined `#id` references costs about 10 % of the loading time at
  these sizes. It is on by default because the parser drops such references silently; turn it off with
  `check_references=False` when that trade-off is not wanted.
* **Schema check** (`--schema-check`) roughly triples loading time; it is optional for that reason.
* **Parallel federation** (`--jobs`) helps once models take seconds to read: 2.4× faster for three 10 000-element
  models, no gain for 1 000-element models (process start-up costs as much as the work saved).
* Comparison uses an index of each model by GlobalId that is built once and cached on the model.

These are the first published measurements of the toolkit, so there is no earlier baseline to compare with; no
speed-up over earlier versions is claimed. Larger real-world models (hundreds of MB) have not been benchmarked yet.
