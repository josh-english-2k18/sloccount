# sloccount

![SLOCCount Screenshot](screenshot.png)

### Overview of the Tool

This Python script is a **highly sophisticated, professional-grade code analysis tool** that extends the classic SLOCCount concept (originally by David A. Wheeler) with modern features and full integration of the **COCOMO II Post-Architecture model** for software cost/effort estimation.

Core capabilities:
- Counts **physical Source Lines of Code (SLOC)**, comments, blanks, and a lightweight cyclomatic complexity metric.
- Supports **30+ languages/config file types** with accurate comment handling.
- Intelligently **excludes auto-generated code** and common build artifacts.
- Runs **in parallel** for speed on large codebases.
- Provides **COCOMO II-based estimates** of effort (person-months), schedule (months), optimal team size, and total cost.
- Includes basic **Git repository statistics**.
- Outputs in a beautifully formatted text report, JSON, or CSV.

It is clearly designed for real-world use in engineering teams, consulting, or valuation scenarios (e.g., assessing acquired codebases, estimating maintenance costs, or valuing open-source projects).

### Architecture & Design Highlights

The code is **modern, clean Python 3** (type hints, dataclasses, concurrent.futures, argparse) and very well-structured:

- **Language definitions** are centralized in a `LanguageDef` dataclass + `LANGUAGES` dict → easy to extend.
- **File discovery** (`ProjectScanner`) respects `.gitignore`, common ignores (`node_modules`, `venv`, etc.), and handles both extensions and exact filenames (e.g., `Dockerfile`, `CMakeLists.txt`).
- **Analysis** is cleanly separated:
  - `CodeAnalyzer` holds configuration (salary, overhead, COCOMO drivers).
  - Per-file analysis detects generated code, removes comments, counts SLOC/complexity.
  - Parallelized via `ProcessPoolExecutor`.
- **COCOMO II** implementation is faithful to the 2000 calibration (A=2.94, B=0.91, etc.) with preset scale factor bundles for the classic modes.
- **Reporting** is excellent: the text output is visually polished with ASCII art, proper formatting, and clear sections.

### Detailed Breakdown of Key Components

#### 1. Language Support & Counting Logic
- Broad, practical coverage (programming + config/markup).
- Comment handling:
  - Single-line: language-specific prefixes (`#`, `//`, `--`).
  - Multi-line: start/end pairs (e.g., `/* */`, `""" """`).
  - Removal uses a simple non-greedy regex before line-by-line processing → prevents comment lines from being counted as SLOC or inflating complexity.
- Complexity metric: **keyword occurrence counting per code line** (e.g., `if`, `for`, `case`, `&&`). Language-specific lists (extra keywords for SQL, Rust, etc.). Simple but effective proxy for cyclomatic complexity.
- Generated code detection: checks first 1000 characters for common markers ("auto-generated", "do not edit", etc.) → excludes from SLOC and aggregation (excellent for skipping protobufs, ANTLR output, etc.).
- Test file flagging: heuristic (`test`/`spec` in path) — useful but not used in current reporting.

#### 2. File Scanning & Ignoring
- Walks all provided paths with `os.walk`.
- Loads and respects `.gitignore` patterns via `fnmatch`.
- Hard-coded sensible defaults (`.git`, `node_modules`, `build`, etc.).
- Fast extension → language lookup via pre-inverted dicts.

#### 3. Parallel Analysis
- Uses `ProcessPoolExecutor` (CPU-bound regex/text processing).
- Picklable wrapper function to work around multiprocessing limitations.
- Scales with `--workers` (defaults to CPU count).

#### 4. COCOMO II Implementation
- Faithful to the Post-Architecture model:
  - Scale factors preset by mode:
    - **Organic**: higher SF values → lower exponent → better scaling for familiar, stable projects.
    - **Semidetached**: intermediate.
    - **Embedded**: lower SF → higher exponent → reflects tighter constraints.
  - Effort multipliers fixed at 1.0 (nominal) — conservative baseline.
  - Formulas:
    - `E = 0.91 + 0.01 × ΣSF`
    - `Effort (PM) = 2.94 × (KSLOC^E) × EM`
    - `Schedule (months) = 3.67 × (Effort^(0.28 + 0.2×(E−0.91)))`
    - Cost = Effort × (salary/12) × overhead
- Default salary $123k and overhead 2.4× are realistic US tech industry averages (2020s–2026 context).

#### 5. Git Integration
- Simple but useful: counts unique authors and total commits via `git shortlog` and `git rev-list`.
- Only runs on the first provided path — sufficient for single-repo analysis.

#### 6. Output Formats
- **Text**: The standout feature — centered title, boxed sections, formatted numbers/currency, percentage bars implicitly via sorting.
- **JSON**: Full structured output (ideal for tooling).
- **CSV**: Language summary only.

### Strengths & Professional Touches
- **Robustness**: Silent error handling on file reads, UTF-8 with fallback.
- **Performance**: Parallel + lightweight regex → handles 100k+ LOC codebases quickly.
- **Extensibility**: Adding a language is ~2 lines in `LANGUAGES`.
- **Practical defaults**: Salary/overhead, ignores, generated detection all tuned for real projects.
- **No external dependencies** beyond standard library + common tools (git).
