# USB Sentinel — USB-Based Data Theft Prevention System

**Record & Deter.** A Windows desktop application (Python + Tkinter + SQLite) that makes every
deliberate file transfer to a USB device an *explicit, reasoned and auditable* act: a deterministic
harness coordinates six specialised agents to identify the device and file, classify the file,
require a reason, perform a controlled copy, append a SHA-256 hash-chained audit record and flag
suspicious patterns for review.

No AI services, no cloud, no paid APIs and no third-party packages. Everything is plain,
inspectable Python standard-library code.

---

## 1. What it is — and what it honestly is not

**It is** a controlled transfer workflow with a metadata-only, tamper-evident audit trail:

- A user must explicitly pick a destination, explicitly pick a file, see its rule-based
  classification, choose a predefined reason and press **Transfer to USB**.
- Every completed or failed copy attempt is recorded in an append-only, hash-chained audit log.
- The file's **contents are never stored** in the audit database — only metadata.
- Alerts flag unusual patterns for an administrator, but they never block or undo a transfer.
- The Audit Integrity page and a headless CLI verify the chain and detect out-of-band edits.

**It is not** a system-wide USB data-loss-prevention driver. Be clear about the boundaries:

| Boundary | Reality |
|---|---|
| Interception scope | Only transfers that go through USB Sentinel's own **File Transfer** page are controlled and audited. Explorer drag-and-drop, command-line `copy`, or other programs writing to a USB drive are **not** intercepted or blocked. |
| USB detection | Removable drives are enumerated through the Windows Win32 API (`GetLogicalDrives` / `GetDriveTypeW` = `DRIVE_REMOVABLE`). Drives are listed when media is present; the app never scans any folder automatically. |
| Tamper evidence vs. tamper proof | The hash chain + sealed anchor make casual modification, deletion or truncation **evident**, not impossible. Someone who can rewrite both the database and the anchor file and recompute every hash can forge a consistent chain. Protect the data folder with OS permissions (or copy the anchor elsewhere) for stronger guarantees. |
| Classification | Transparent rule-based matching on the **file name only** (extension + keywords). It does not open or understand file contents. |
| Anomaly detection | Simple, configurable threshold rules (large transfer, repeated transfer, rapid burst, off-hours sensitive transfer). Flags for review only — no blocking, no automatic response. |
| Mock USB | A deterministic local folder (`mock_usb/`) that behaves as a USB destination for safe demos and tests. |
| Single-user desktop app | SQLite is accessed through short-lived connections; it is not a multi-user server or a hardened audit appliance. |

---

## 2. Quick start

Requirements: **Python 3.12+** with Tkinter (included in the official Windows installer). No
`pip install` step is needed — see [`requirements.txt`](requirements.txt).

```powershell
# From the project folder (C:\Users\KiTE\Downloads\OPENCODE)
python -m usb_sentinel                     # launch the desktop application
python -m usb_sentinel --home D:\demo-data # use a specific data folder
python -m usb_sentinel --verify            # headless integrity check (exit 0 = valid, 1 = issues)
python -m usb_sentinel --version
```

By default the data folder is resolved in this order:

1. `--home DIR`
2. `USB_SENTINEL_HOME` environment variable
3. `%LOCALAPPDATA%\USBSentinel` on Windows (`~/.usb_sentinel` elsewhere)

On first launch the folder is created and seeded with `config.json`, `rules.json`, `audit.db`
(with its sealed `audit.anchor.json`) and the `mock_usb/` folder.

---

## 3. Demo scenario (the intended walkthrough)

1. **Launch** `python -m usb_sentinel`.
2. **USB Devices** → the **Mock USB (Demo)** destination is listed (plus any real removable drive
   currently attached). Select it and press **Use selected as destination**, or pick it directly on
   the File Transfer page.
3. **File Transfer** → click **Browse…** and choose a synthetic `Internal_Exam_Schedule.pdf`.
   The Classification Preview shows **Confidential**, rule `R-EXAM`, and a plain-language
   explanation of why.
4. **Reason** → pick a predefined reason such as **Academic Work** (a missing or unknown reason is
   rejected before any copy or audit event).
5. Press **Transfer to USB**. The right-hand checklist walks through the seven deterministic
   stages live; the **Last transfer result** panel shows the event ID, sequence number, timestamp,
   destination, hash-chain links, transfer status and any anomaly alerts.
6. **Dashboard** → totals, successful/failed counts, flagged activities, connected devices, recent
   transfers and recent alerts all update.
7. **Audit Logs** → searchable history. Select a row to inspect every metadata field and hash.
8. **Security Monitoring** → alerts raised (e.g. `LARGE_TRANSFER` for the 120 MB synthetic file),
   with thresholds and allowed reasons shown alongside.
9. **Audit Integrity** → **Verify hash chain now** → `AUDIT LOG INTACT` with the recomputed
   per-record checks and the sealed anchor state.

A headless version of the same walkthrough (including a missing-reason rejection and a tamper
demonstration on a temporary copy of the database) is available:

```powershell
python scripts/demo.py            # runs in a temporary folder and cleans up
python scripts/demo.py --keep     # keeps the temporary data folder
python scripts/make_demo_files.py # writes synthetic demo files into <data folder>\synthetic\
```

The demo prints the full workflow, confirms that the synthetic content marker is **not** present
in `audit.db`, shows classification examples and then edits a record directly in SQLite and shows
the verifier reporting `MODIFIED_RECORD`.

---

## 4. Architecture

```
                 ┌──────────────────────────── Agent Harness ────────────────────────────┐
                 │  deterministic orchestration, no AI decisions                         │
                 └───────────────────────────────┬───────────────────────────────────────┘
                                                 │
   Device Monitor ──▶ File Activity ──▶ Classification ──▶ Reason Capture
                                                 │
                                                 ▼
                                   Controlled file transfer (streamed copy)
                                                 │
                                                 ▼
                              Audit Agent (SQLite append + SHA-256 hash chain + anchor)
                                                 │
                                                 ▼
                              Anomaly Detection Agent (alerts only, never blocks)
```

| # | Agent | Module | Responsibility |
|---|---|---|---|
| 1 | **Device Monitor Agent** | `usb_sentinel/agents/device_monitor.py`, `devices.py` | Enumerates connected Windows removable drives (Win32 API via `ctypes`) and provides the deterministic mock USB folder (`MOCK-USB-0001`). Checks a device is still available before a transfer. |
| 2 | **File Activity Agent** | `usb_sentinel/agents/file_activity.py`, `fileops.py` | Validates the selected source file, reports its metadata, and performs the **controlled copy** (1 MiB streaming chunks, temporary `.part` file, `fsync`, size check, atomic rename, no overwrite, partial-file cleanup). |
| 3 | **Classification Agent** | `usb_sentinel/agents/classification.py`, `classifier.py` | Assigns Public / Internal / Confidential / Restricted from `rules.json` using only the file name and extension. Highest matching level wins; explanation and matched rule IDs are recorded. |
| 4 | **Reason Capture Agent** | `usb_sentinel/agents/reason_capture.py` | Requires one of the predefined reasons from `config.json` (`Academic Work`, `Official Work`, `Approved Sharing` by default). Rejects a missing or unknown reason before anything is copied or logged. |
| 5 | **Audit Agent** | `usb_sentinel/agents/audit.py`, `database.py` | Appends one metadata record per transfer attempt, maintains the SHA-256 hash chain and the sealed anchor, and verifies integrity. Exposes **no update or delete operations**. |
| 6 | **Anomaly Detection Agent** | `usb_sentinel/agents/anomaly_detection.py` | Evaluates completed transfers for large, repeated, burst and off-hours sensitive patterns and stores alerts. Never blocks, delays or reverts a transfer. |

The **Agent Harness** (`usb_sentinel/harness.py`) is the single entry point used by both the GUI and
the scripts. Its `execute_transfer(TransferRequest, progress=...)` runs the stages in fixed order:

`device → file → classify → reason → transfer → audit → anomaly`

and reports each stage as `pending / running / done / failed / skipped` to the progress callback.

### Outcome semantics

- **Rejected before transfer** (device missing, file invalid, reason missing/invalid): nothing is
  copied and **no audit event is created**; the result has `ok=False` and the failing stage.
- **Copy failure** (e.g. disk full, destination vanished): wrapped as `TransferError`; an audit event
  **is** recorded with `transfer_status='FAILED'` and a `failure_reason`; anomaly evaluation is
  skipped.
- **Copy succeeded**: the audit event is appended as `COMPLETED`, then anomaly evaluation runs.
  If anomaly evaluation itself errors, the completed transfer and its audit record remain valid and
  `anomaly_error` is reported.
- If the **audit record cannot be written** after a copy, the result is `ok=False`, stage `audit`,
  with an explicit message — the copy is never silently treated as successful.

---

## 5. Classification rules

Rules live in `<data folder>\rules.json` and are editable. Each rule has an `id`, `name`, `level`,
`extensions`, `keywords` and `description`. A rule matches when the extension matches (`*` matches
any extension) and, if the rule lists keywords, at least one keyword appears anywhere in the
lower-cased file name. When several rules match, the **highest level wins**; lower-level matches are
mentioned in the explanation.

Levels, lowest to highest: **Public → Internal → Confidential → Restricted**.

| Rule | Level | Matches (file name only) |
|---|---|---|
| `R-EXAM` | Confidential | Keywords such as `exam`, `question_paper`, `answer_key`, `admit_card`, `marksheet`, `result_sheet`, `evaluation_scheme` |
| `R-CRED` | Restricted | Keywords such as `password`, `credential`, `private_key`, `secret`, `aadhaar`, `pan_card`, `passport`, `bank_statement`, `medical_record`, `id_card` |
| `R-FIN` | Confidential | Keywords such as `payroll`, `salary`, `invoice`, `budget`, `financial`, `contract`, `tender`, `confidential`, `appraisal`, `audit_report`, `board_notes` |
| `R-KEY` | Restricted | Extensions `.pem .key .pfx .p12 .keystore .jks .ppk` |
| `R-SRC` | Confidential | Source / script / configuration extensions (`.py .js .ts .java .cs .sql .env .ini .cfg .ps1 .sh .bat …`) |
| `R-ARCHIVE` | Confidential | Archive and database extensions (`.zip .rar .7z .tar .gz .db .sqlite .bak …`) |
| `R-INTERNAL` | Internal | Common office document formats (`.doc .docx .xls .xlsx .ppt .pptx .pdf .txt .csv .md …`) |
| `R-PUBLIC` | Public | Common image, audio and video extensions (`.jpg .jpeg .png .mp4 .mp3 …`) |
| `R-DEFAULT` | Internal | Fallback applied when nothing matches; never written in `rules.json` |

Examples:

| File name | Classification | Why |
|---|---|---|
| `Internal_Exam_Schedule.pdf` | Confidential | `R-EXAM` keyword `exam` overrides `R-INTERNAL` |
| `Confidential_Payroll_2026.xlsx` | Confidential | `R-FIN` keywords |
| `private_key.pem` | Restricted | `R-CRED` keyword and `R-KEY` extension |
| `aadhaar_scan.jpg` | Restricted | `R-CRED` keyword overrides `R-PUBLIC` extension |
| `meeting_notes.txt` | Internal | `R-INTERNAL` extension |
| `holiday_photo.jpg` | Public | `R-PUBLIC` extension |
| `archive.xyz` | Internal | No match → default level |

`scripts/make_demo_files.py` creates synthetic files with these names (clearly labelled fake filler
bytes) to exercise the rules.

---

## 6. Audit log and integrity

### Recorded fields (metadata only)

| Field | Notes |
|---|---|
| `seq` | Contiguous sequence number starting at 1 (also the chain position) |
| `event_id` | Random UUID4 identifier (`events.event_id`, unique) |
| `timestamp_utc` | Fixed-format UTC timestamp (`YYYY-MM-DDTHH:MM:SS.ffffffZ`) |
| `username` | Windows username (`getpass.getuser()`) |
| `file_name` | Base name of the file |
| `source_path` | Full path of the explicitly selected source file |
| `destination_device` | e.g. `MOCK (Mock USB (Demo))` or `E My USB Drive` |
| `device_id` | `MOCK-USB-0001` or `VOL-{volume serial:08X}` when available |
| `destination_path` | Where the copy was written (empty for failed/rejected copies) |
| `file_size` | Size in bytes |
| `classification` | Public / Internal / Confidential / Restricted |
| `classification_rules` | JSON list of matched rule IDs (e.g. `["R-EXAM"]`) |
| `reason` | Predefined reason chosen by the user (validated before any copy or audit record) |
| `transfer_status` | `COMPLETED` or `FAILED` |
| `failure_reason` | Error text for failed copies (NULL otherwise) |
| `prev_hash` | Record hash of the previous event; 64 zeros for event #1 |
| `record_hash` | SHA-256 hash binding this record to the chain |

**File contents are never stored.** The database contains only the fields above and alert rows.
File bytes go straight from the source to the destination; nothing is read into the audit log.

### Hash chain

```
record_hash = SHA-256( prev_hash + "|" + compact_sorted_JSON(record metadata) )
```

where the JSON payload covers all fields except `record_hash`: `seq`, `event_id`,
`timestamp_utc`, `username`, `file_name`, `source_path`, `destination_device`, `device_id`,
`destination_path`, `file_size`, `classification`, `classification_rules`, `reason`,
`transfer_status`, `failure_reason` and `prev_hash`. The genesis `prev_hash` is 64 zeros.

### Append-only behaviour

- The Audit Agent exposes only `record(...)`, read helpers and verification — no update or delete.
- SQLite triggers `events_no_update` and `events_no_delete` abort any `UPDATE` or `DELETE` on the
  `events` table.
- After every append the Audit Agent rewrites a separate **sealed anchor** file
  (`audit.anchor.json`) containing the latest `seq`, record `count`, `head_hash` and `sealed_at_utc`.
  It is written to a `.tmp` file and atomically renamed into place (with brief retries if Windows
  reports a transient sharing violation from a scanner or indexer).

### Verification

`AuditAgent.verify_chain()` (used by the **Audit Integrity** page and `python -m usb_sentinel --verify`)
recomputes every hash, walks the chain and checks the anchor. Issue codes:

| Code | Meaning |
|---|---|
| `MODIFIED_RECORD` | A stored record's content no longer matches its SHA-256 record hash (or the row is malformed). |
| `BROKEN_LINK` | A record's `prev_hash` does not equal the previous record's hash. |
| `SEQUENCE_GAP` | Sequence numbers are not contiguous from #1 (e.g. rows removed from the middle). |
| `ANCHOR_MISMATCH` | The database tail (sequence count / head hash / head record) disagrees with the sealed anchor — this is how tail truncation, appended-outside-app rows or a missing/tampered anchor are reported. |

The UI and CLI report `VALID` or `INVALID` with the issue list, checked event count, database head
and anchor state. The Audit Integrity page also includes the honest limitation statement described in
section 1.

---

## 7. Anomaly detection (alerts only — never blocks)

Configured in `<data folder>\config.json` under `anomaly`; reload in the app from the **Security
Monitoring** page.

| Alert type | Severity | Default trigger |
|---|---|---|
| `LARGE_TRANSFER` | MEDIUM | Completed file size ≥ `large_transfer_mb` (default 100 MB) |
| `REPEATED_TRANSFER` | HIGH | ≥ `repeat_threshold` (3) completed transfers of the **same file name by the same user** within `repeat_window_minutes` (10) |
| `RAPID_BURST` | HIGH | ≥ `burst_threshold` (5) completed transfers by the **same user** within `burst_window_minutes` (5) |
| `OFF_HOURS_SENSITIVE` | LOW | Completed transfer of a `Confidential`/`Restricted` file outside working hours, by machine-local clock, default 22:00–06:00 (`off_hours_enabled: true`) |

Only `COMPLETED` transfers are evaluated. Each alert is stored in the `alerts` table with its
message and machine-readable details. Alerts run **after** the copy and audit record and never block,
delay or revert a transfer. The **Security Monitoring** page shows the live thresholds and an
explicit "monitoring only" notice.

---

## 8. Controlled transfer mechanics

- The source must be an existing regular file, and must not already be inside the destination folder.
- Bytes are streamed in 1 MiB chunks to a hidden partial file (`.<name>.<random>.part`), flushed and
  `fsync`-ed, checked for exact byte count, then atomically renamed into place.
- **Existing destination files are never overwritten**: a collision produces `name (1).ext`,
  `name (2).ext`, and so on.
- On any error the partial file is removed and a `TransferError` is raised; the harness records the
  failure in the audit log and reports it in the UI.
- Paths are handled with `pathlib`/`os`; the copy is strictly local file I/O.

---

## 9. User interface

A dark, cybersecurity-themed Tkinter UI with a left navigation sidebar, page header and six pages:

| Page | Contents |
|---|---|
| **Dashboard** | Stat cards (total transfers, successful, flagged activities, connected USB devices), recent transfers table, recent anomaly alerts. |
| **USB Devices** | Detection banner, removable + mock device table (device, drive, type, device ID, filesystem, capacity, free, path), "Use selected as destination", "Open mock USB folder". |
| **File Transfer** | Destination selector, explicit file browse, live **classification preview** with level badge and rule explanation, mandatory reason selector, **Transfer to USB**, live 7-stage agent checklist, detailed last-result panel. |
| **Audit Logs** | Search + status filter, history table (newest first), full metadata/hash detail for the selected row. |
| **Security Monitoring** | Alert count cards, "monitoring only" notice, alerts table, alert detail, live detection thresholds + allowed reasons + config locations with **Reload config.json**. |
| **Audit Integrity** | One-click chain verification, VALID/INVALID status, checked counts, DB head vs. sealed anchor, findings list, per-record check table with OK / tampered markers, and the honest tamper-evidence explanation. |

Display scaling: the layout is built from logical pixel metrics scaled to the real display DPI when
the full design-size window fits on screen; otherwise it falls back to 100 % so nothing is clipped on
high-DPI displays with limited resolution.

---

## 10. Configuration files

`config.json` (created with defaults on first run):

```json
{
  "allowed_reasons": ["Academic Work", "Official Work", "Approved Sharing"],
  "mock_usb_folder": "mock_usb",
  "anomaly": {
    "large_transfer_mb": 100,
    "repeat_threshold": 3,
    "repeat_window_minutes": 10,
    "burst_threshold": 5,
    "burst_window_minutes": 5,
    "off_hours_enabled": true,
    "off_hours_start": 22,
    "off_hours_end": 6,
    "off_hours_levels": ["Confidential", "Restricted"]
  }
}
```

Invalid configuration (bad JSON, empty reason list, out-of-range values) raises a clear
`ConfigError`; in `--verify` mode the CLI exits with code 2.

Data folder contents:

```
<data folder>\
  config.json          thresholds, allowed reasons, mock folder name
  rules.json           editable classification rules
  audit.db             SQLite database: events (append-only triggers) and alerts
  audit.anchor.json    sealed anchor: latest seq, count, head hash, sealed time
  mock_usb\            deterministic mock USB destination
  synthetic\           created by scripts\make_demo_files.py / demo.py (optional)
```

---

## 11. Testing

The suite uses only the built-in `unittest` module (no pytest needed):

```powershell
python -m unittest discover -s tests -t . -v
```

**Result at the time of writing: 126 tests, all passing** (about 24 s on the development machine).

| Test module | Coverage |
|---|---|
| `tests/test_classifier.py` | Rule matching, precedence, default level, explanation, malformed rule files |
| `tests/test_fileops.py` | File inspection, streamed copies, no-overwrite naming, missing destination, partial-file cleanup, error wrapping |
| `tests/test_devices.py` | Mock device identity, availability checks, Windows enumeration safety |
| `tests/test_reason.py` | Required reasons, case-insensitivity, rejection of blank/unknown reasons |
| `tests/test_audit.py` | Record fields, hash-chain computation, append-only triggers, anchor behaviour, anchor-replace retry, tamper/gap/truncation detection |
| `tests/test_anomaly.py` | Large, repeated, burst and off-hours alerts, windows and thresholds, non-blocking behaviour |
| `tests/test_harness.py` | End-to-end orchestration, rejection paths, failed copies audited, workflow stages and progress callbacks |
| `tests/test_performance.py` | Recording step under 50 ms and verification speed |
| `tests/test_ui.py` | Real Tk window: all pages render/navigate, full transfer updates every page, missing reason/file dialogs, duplicate-transfer naming, tampering shown on the Integrity page; display-scale selection and 100 % fallback |

Performance test assertions (30 sequential records): mean `audit.record` < 50 ms, median
`audit.record` < 50 ms, and median `record + anomaly evaluate` < 50 ms. One representative run
printed (individual maxima vary with machine load and background antivirus scans):

```
[performance] audit.record: mean=17.26 ms, median=13.35 ms, p95=18.28 ms, max=116.32 ms over 30 events
[performance] record + anomaly evaluate: mean=21.73 ms, median=17.71 ms, max=119.94 ms
[performance] verify_chain over 200 records: 13.79 ms
```

---

## 12. Benchmark — 1 MB, 50 MB and 500 MB synthetic files

Measured with `python scripts/benchmark.py --out benchmark_results.md` (Windows, Python 3.13.7,
16 logical CPUs, temporary folder on the local SSD). Each synthetic file is generated by the
benchmark, transferred through the full harness to the mock USB folder, and removed after each run.
Results are also stored in [`benchmark_results.md`](benchmark_results.md).

| Synthetic size | Runs | Copy mean (ms) | Throughput (MB/s) | Classification (ms) | Audit record mean (ms) | Audit record median (ms) | Audit p95 (ms) | Audit max (ms) | Anomaly eval (ms) | End-to-end mean (ms) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 MB | 10 | 11.7 | 110 | 0.06 | 13.75 | 13.55 | 15.84 | 15.84 | 12.04 | 43.1 |
| 50 MB | 5 | 117.2 | 427 | 0.07 | 17.33 | 17.14 | 19.24 | 19.24 | 13.21 | 151.7 |
| 500 MB | 3 | 713.4 | 704 | 0.05 | 17.50 | 17.06 | 19.32 | 19.32 | 14.07 | 749.7 |

- **Recording-step target (< 50 ms mean per operation): MET** — worst size mean was 17.50 ms
  (500 MB run); the audit log was verified `VALID` (18 records) after the benchmark.
- Copy time grows linearly with file size; audit recording and anomaly evaluation are independent of
  file size (they use metadata only).
- These numbers are wall-clock measurements from one machine; USB flash write speed, spinning disks
  and OS caching will change copy throughput. Re-run `python scripts/benchmark.py` on your hardware
  for your own figures (`--quick` uses fewer iterations).

---

## 13. Scripts

| Script | Purpose |
|---|---|
| `python scripts/make_demo_files.py [--home DIR] [--size-mb N]` | Create synthetic demo files (`Internal_Exam_Schedule.pdf`, `Exam_Results_2026.xlsx`, `Confidential_Payroll_2026.xlsx`, `aadhaar_scan.jpg`, `private_key.pem`, `meeting_notes.txt`, `holiday_photo.jpg`, …) in `<home>\synthetic`. All filler bytes are clearly labelled fake. |
| `python scripts/demo.py [--home DIR] [--keep]` | Headless full walkthrough: agents, mock USB, missing-reason rejection, classification preview, successful transfer, audit record, metadata-only check, verification, classification examples and a tamper demonstration. Uses a temporary folder and cleans up unless `--home`/`--keep` is given. |
| `python scripts/benchmark.py [--quick] [--out FILE] [--keep]` | Synthetic 1 MB / 50 MB / 500 MB transfer benchmark with copy, classification, audit record, anomaly evaluation and end-to-end timings. Checks available disk space and skips a size it cannot fit. |

---

## 14. Project structure

```
usb_sentinel/
  __main__.py              CLI entry point (--home, --verify, --version)
  harness.py               Agent Harness + TransferRequest / TransferResult
  agents/
    device_monitor.py      Agent 1 - removable drives + mock USB
    file_activity.py       Agent 2 - file inspection + controlled copy
    classification.py      Agent 3 - rule-based classification
    reason_capture.py      Agent 4 - mandatory predefined reason
    audit.py               Agent 5 - append-only audit log, hash chain, anchor, verification
    anomaly_detection.py   Agent 6 - non-blocking alerts
  classifier.py            default rules, rule loading/validation, matching
  config.py                Settings, paths, config.json handling
  database.py              SQLite schema, append-only triggers
  devices.py               Win32 removable drive enumeration, mock device
  fileops.py               streaming copy, atomic rename, cleanup
  models.py                DeviceInfo, FileInfo, Classification, AuditEvent, Alert, VerificationReport
  utils.py                 UTC timestamps, hashing helpers, formatting
  ui/
    app.py                 SentinelApp window, sidebar, header, routing
    theme.py               colours, fonts, DPI scaling, ttk styles
    widgets.py             cards, stat cards, tables, text panels, buttons
    pages/                 dashboard, devices, transfer, audit_logs, monitoring, integrity
tests/                     unittest suite (126 tests)
scripts/                   demo.py, make_demo_files.py, benchmark.py, _common.py
benchmark_results.md       latest measured benchmark output
requirements.txt           "standard library only" note
README.md                  this document
```

---

## 15. Implemented vs. possible future work

**Implemented**

- Six-agent deterministic harness with live seven-stage progress reporting.
- Real Windows removable-drive enumeration via Win32 `ctypes` plus a deterministic mock USB folder.
- Explicit file selection, classification preview, mandatory reason capture.
- Controlled streaming copy with atomic completion, no overwrite and cleanup on failure.
- Append-only SQLite audit log (append-only triggers), SHA-256 hash chain and sealed anchor.
- Integrity verification with tampered-record, broken-link, sequence-gap and anchor-mismatch
  detection, in both the GUI and the `--verify` CLI.
- Non-blocking anomaly alerts (large, repeated, rapid burst, off-hours sensitive) with tunable
  `config.json` and editable `rules.json`.
- Professional dark-themed desktop UI: Dashboard, USB Devices, File Transfer, Audit Logs, Security
  Monitoring, Audit Integrity.
- Demo, synthetic-file, benchmark scripts and a 126-test suite including GUI and performance tests.

**Not included / possible future work**

- System-wide interception or blocking of transfers made outside this application (would require OS
  filter drivers or file-system minifilter components — deliberately out of scope here).
- Tamper-proof (hardware-sealed or remote) audit anchoring; the current anchor is a local sealed file
  and the documentation is explicit that the chain is tamper-evident.
- Content-based inspection or DLP fingerprinting (classification is name-based by design).
- Per-user accounts, role-based admin login, encryption of the audit database, and multi-seat
  database concurrency.
- Automated responses to alerts (quarantine, device block, notifications) — alerts are review-only
  per the brief.

---

## 16. Privacy and safety notes

- The audit database intentionally contains **no file contents**. Only the metadata listed in
  section 6 is stored.
- Avoid pointing the app at real personal or institutional documents when demonstrating; run
  `scripts/make_demo_files.py` to create synthetic files.
- Use a dedicated `--home` (or `USB_SENTINEL_HOME`) folder when experimenting so your real app-data
  folder stays clean.
- The app never scans folders on its own: a file is only inspected or copied after you explicitly
  select it.
