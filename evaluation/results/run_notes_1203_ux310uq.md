# Run notes of 2026-12-03, ASUS UX310UQ: the card detector bench (excerpt)

An English excerpt of the notes kept on the notebook that night. The full notes are in Chinese, name people and
internal files, and are not published. Nothing here was measured again. It records where two result files were made,
how the notebook's two graphics chips were told apart, and what one field in those files means.

## `card_v2_bench.json`

* Host: ASUS UX310UQ (UX310UQK, Intel i7-7500U, Windows 10), the UGen300 on its USB-C port.
* When: 2026-12-03, 00:28 to 00:32, with `tools/card_v2_bench.py`. The file's `date` is the start.
* The card pack's HEF and ONNX were copied into `planb_hef/card_v2/` on the notebook before the run. That folder is
  not in git.
* `files/card_yolox_tiny_640.hef/same_as_desktop` is `false` in this file and in every other card bench file. It is
  not a mismatch. The tool compares each file's SHA-256 with `evaluation/card_v2_heldout_manifest.json`, and that
  manifest lists the ONNX only, so the HEF has nothing to be compared with. The HEF's hash in the file (`6ad6075b...`)
  is the hash written down where the pack was built.
* The 19 public photos on the notebook were the same bytes as on the development PC (`photos/same_bytes_as_desktop`).
* Speed, as in the file: one 1920x1080 frame cut into 9 tiles, 20 times each. UGen300: 161.2 ms median, 162.9 ms p95.
  CPU, onnxruntime, 2 threads: 1,242.7 ms median, 1,330.2 ms p95.

## `card_v2_bench_ux310uq_dml.json`: which graphics chip is which

* The same notebook, the same night, 00:49 to 00:58, in a separate Python environment with `onnxruntime-directml`
  1.23.0. The product's environment was not changed.
* DirectML device 0 is the Intel HD 620 and device 1 is the NVIDIA GeForce 940MX. How it was checked: each device ran
  for 20 s while Windows' GPU engine counters were read
  (`Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine`). With device 0, the 3D engine of the adapter that
  drives the screen (the HD 620) read 97%. With device 1, the 3D engine of the 940MX read 93%.
* Drivers: HD 620 27.20.100.8682 (2020-09-05), GeForce 940MX 30.0.15.1277.
* The same check was not made on the TUF A16, so its `dml0` and `dml1` are not assigned to a chip by measurement.
