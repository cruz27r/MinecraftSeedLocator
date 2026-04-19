# Minecraft Seed Locator

Local Minecraft Java seed scanner built on top of the Cubiomes C library.

## Structure

- `seed_scanner.py`: main CLI scanner with the user-editable conditions block at the top.
- `cubiomes_py.py`: Python `ctypes` wrapper over the local native library.
- `cubiomes_interface.c`: thin C bridge used by the Python wrapper.
- `cubiomes/`: vendored Cubiomes source used for biome and structure queries.
- `test_cubiomes_py.py`: smoke test for the native library and wrapper.

## Build

```bash
make
```

This produces `libcubiomes_interface.dylib` in the project root.

## Run

```bash
python3 seed_scanner.py
python3 seed_scanner.py --start 0 --end 100000
```

Scan results are written to `results.txt`, which is intentionally ignored.

## Notes

- The scanner currently targets Minecraft Java `1.21.1`.
- Biome conditions can be centered on either `origin` or the actual computed `spawn`.
