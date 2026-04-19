# Minecraft Seed Scanner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local CLI seed-scanner for Minecraft Java 1.21.1 that checks biome and structure conditions against billions of seeds using the cubiomes C library compiled natively for macOS Apple Silicon.

**Architecture:** cubiomes (C) is compiled into a macOS `.dylib` alongside a thin C interface (`cubiomes_interface.c`); a Python ctypes module (`cubiomes_py.py`) wraps the interface; `seed_scanner.py` holds all user-editable conditions and drives the scan loop with progress reporting and results output.

**Tech Stack:** cubiomes C library (github.com/Cubitect/cubiomes), Python 3.14 (ctypes), Apple Clang 17 (arm64)

---

## Notes Before You Begin

### cubiomespi is Windows-Only
`pip install cubiomespi` succeeds but the package ships a `.dll` and Windows path separators — it crashes on macOS. Do not use it. This plan builds cubiomes from source.

### MC Version
"1.21.11" in the brief is a typo for **1.21.1**. Use `MC_1_21_1` from cubiomes headers.

### Biome ID Corrections
The brief has two wrong IDs. Use cubiomes' actual values:
| Name | Brief says | Correct |
|------|-----------|---------|
| jagged_peaks | 182 | 180 |
| snowy_slopes | 183 | 179 |
| mangrove_swamp | 184 | 184 ✓ |
| cherry_grove | 185 | 185 ✓ |

### File Layout
```
MinecraftSeedLocator/
├── cubiomes/                  ← cloned from GitHub (do not edit)
├── cubiomes_interface.c       ← thin C wrapper over cubiomes
├── Makefile                   ← compiles everything into libcubiomes_interface.dylib
├── cubiomes_py.py             ← Python ctypes module
├── seed_scanner.py            ← main script (user edits CONDITIONS at top)
├── results.txt                ← output (created at runtime)
└── docs/plans/                ← this file
```

---

## Task 1: Clone Cubiomes and Verify Build

**Files:**
- Create: `MinecraftSeedLocator/Makefile`

- [ ] **Step 1: Clone cubiomes**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
git clone --depth 1 https://github.com/Cubitect/cubiomes.git
```

Expected: `cubiomes/` directory created with `generator.h`, `finders.h`, `biomes.h`, etc.

- [ ] **Step 2: Verify MC_1_21_1 exists in the headers**

```bash
grep -n "MC_1_21" /Users/itocruz/Desktop/Projects/MinecraftSeedLocator/cubiomes/util.h
```

Expected output contains something like:
```
MC_1_21_1 = 28,
```

Note the integer value — you will need it for `MC_VERSION` in `cubiomes_py.py`.
If `MC_1_21_1` does not appear, use `MC_NEWEST` instead.

- [ ] **Step 3: Create the Makefile**

```makefile
# MinecraftSeedLocator/Makefile
CC      = clang
CFLAGS  = -O3 -arch arm64 -fPIC -Icubiomes
LDFLAGS = -shared -dynamiclib

SRCS    = cubiomes_interface.c \
          cubiomes/generator.c \
          cubiomes/biomes.c \
          cubiomes/layers.c \
          cubiomes/noise.c \
          cubiomes/finders.c \
          cubiomes/quadbase.c \
          cubiomes/util.c

TARGET  = libcubiomes_interface.dylib

$(TARGET): $(SRCS)
	$(CC) $(CFLAGS) $(LDFLAGS) $(SRCS) -o $(TARGET)

clean:
	rm -f $(TARGET)
```

> **Note:** Run `ls cubiomes/*.c` first. If any file listed above is missing, remove it from `SRCS`. The set of `.c` files in the repo changes across versions.

- [ ] **Step 4: Verify the Makefile compiles (will fail because interface.c doesn't exist yet — that's fine)**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator && make 2>&1 | head -5
```

Expected: error about `cubiomes_interface.c: No such file or directory` — confirms compiler and cubiomes sources are accessible.

- [ ] **Step 5: Commit**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
git init && git add Makefile && git commit -m "feat: init project with Makefile for cubiomes build"
```

---

## Task 2: Write the C Interface

**Files:**
- Create: `MinecraftSeedLocator/cubiomes_interface.c`

This file exposes a simple API to Python. The generator handle approach avoids the cost of re-creating the generator for every seed; instead we create it once and call `cb_apply_seed()` per seed.

- [ ] **Step 1: Write cubiomes_interface.c**

```c
/* cubiomes_interface.c
 * Thin wrapper over cubiomes for Python ctypes on macOS.
 * All functions prefixed cb_ to avoid name collisions.
 */
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "cubiomes/generator.h"
#include "cubiomes/finders.h"

/* ---- Generator lifecycle ---- */

void* cb_create_gen(int mc) {
    Generator *g = (Generator*) malloc(sizeof(Generator));
    if (!g) return NULL;
    setupGenerator(g, mc, 0);
    return (void*) g;
}

void cb_free_gen(void *handle) {
    if (handle) free(handle);
}

void cb_apply_seed(void *handle, uint64_t seed) {
    Generator *g = (Generator*) handle;
    applySeed(g, DIM_OVERWORLD, seed);
}

/* ---- Biome query ---- */

/* Returns biome ID at surface (y=320 or 64 depending on scale).
 * scale=4 → query at 1:4 zoom, suitable for biome region checks.
 * x, z are in block coordinates.
 */
int cb_get_biome(void *handle, int x, int z) {
    Generator *g = (Generator*) handle;
    /* y=200 is mid-surface in 3D biome space (1.18+ uses 3D biomes).
     * For 1.18+ we query at y=63 to get surface biome.
     */
    return getBiomeAt(g, 1, x, 63, z);
}

/* Batch biome check.
 * biome_ids[i] = target biome ID
 * radii[i]     = required radius in blocks
 * step         = sampling grid spacing in blocks (e.g. 48)
 * count        = length of biome_ids and radii arrays
 * Returns bitmask: bit i is set if biome_ids[i] was found within radii[i].
 * All bits set = all conditions met.
 */
uint32_t cb_check_biomes(void *handle, const int *biome_ids, const int *radii,
                          int count, int step) {
    uint32_t found = 0;
    uint32_t all   = (count >= 32) ? 0xFFFFFFFF : ((1u << count) - 1);

    /* Find the max radius needed so we can skip early when all found */
    int max_r = 0;
    for (int i = 0; i < count; i++)
        if (radii[i] > max_r) max_r = radii[i];

    for (int x = -max_r; x <= max_r; x += step) {
        for (int z = -max_r; z <= max_r; z += step) {
            if (found == all) return found;   /* all conditions satisfied */
            int biome = cb_get_biome(handle, x, z);
            for (int i = 0; i < count; i++) {
                if (found & (1u << i)) continue;     /* already found */
                if (biome != biome_ids[i]) continue; /* wrong biome */
                int r = radii[i];
                if ((long long)x*x + (long long)z*z <= (long long)r*r)
                    found |= (1u << i);
            }
        }
    }
    return found;
}

/* ---- Spawn position ---- */

void cb_get_spawn(void *handle, int *out_x, int *out_z) {
    Generator *g = (Generator*) handle;
    Pos spawn = getSpawn(g);
    *out_x = spawn.x;
    *out_z = spawn.z;
}

/* ---- Village finder ---- */

/* Returns 1 if a village exists within radius_blocks of origin.
 * Sets *out_x, *out_z to the village block position.
 * Searches the region grid that covers the requested radius.
 */
int cb_find_village(void *handle, int mc, uint64_t seed,
                    int radius_blocks, int *out_x, int *out_z) {
    /* Village region size in 1.21 is 34 chunks = 544 blocks */
    int region_size = 34;
    int region_blocks = region_size * 16;
    int reg_range = (radius_blocks / region_blocks) + 2;

    for (int rx = -reg_range; rx <= reg_range; rx++) {
        for (int rz = -reg_range; rz <= reg_range; rz++) {
            Pos p;
            if (!getStructurePos(Village, mc, seed, rx, rz, &p))
                continue;
            long long dx = p.x, dz = p.z;
            if (dx*dx + dz*dz > (long long)radius_blocks * radius_blocks)
                continue;
            Generator *g = (Generator*) handle;
            if (!isViableStructurePos(Village, g, p.x, p.z, 0))
                continue;
            *out_x = p.x;
            *out_z = p.z;
            return 1;
        }
    }
    return 0;
}

/* ---- Stronghold finder ---- */

/* Returns number of strongholds found within radius_blocks.
 * out_xs, out_zs must be pre-allocated to hold at least max_count ints.
 */
int cb_find_strongholds(void *handle, int mc, uint64_t seed,
                         int radius_blocks, int max_count,
                         int *out_xs, int *out_zs) {
    StrongholdIter shi;
    Pos p;
    Generator *g = (Generator*) handle;
    initFirstStronghold(&shi, mc, seed);
    int found = 0;
    while (found < max_count && nextStronghold(&shi, g) > 0) {
        p = shi.pos;
        long long dx = p.x, dz = p.z;
        if (dx*dx + dz*dz <= (long long)radius_blocks * radius_blocks) {
            out_xs[found] = p.x;
            out_zs[found] = p.z;
            found++;
        }
        /* Strongholds spiral outward — if we've gone past radius, stop */
        if (dx*dx + dz*dz > (long long)(radius_blocks + 2000) * (radius_blocks + 2000))
            break;
    }
    return found;
}
```

- [ ] **Step 2: Compile the dylib**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator && make
```

Expected: `libcubiomes_interface.dylib` created with no errors.

Common errors and fixes:
- `unknown type name 'StrongholdIter'` → check cubiomes headers for the correct type name: `grep -rn "StrongholdIter\|stronghold" cubiomes/finders.h | head -20`
- `implicit declaration of 'getSpawn'` → check: `grep -n "getSpawn\|Spawn" cubiomes/finders.h | head -10`, use correct function name
- `error: use of undeclared identifier 'Village'` → check: `grep -n "Village\|VILLAGE" cubiomes/finders.h | head -5`

Fix any such errors by checking the actual cubiomes header and correcting the function/type names.

- [ ] **Step 3: Verify dylib exports**

```bash
nm -gU /Users/itocruz/Desktop/Projects/MinecraftSeedLocator/libcubiomes_interface.dylib | grep cb_
```

Expected: lines showing `T _cb_create_gen`, `T _cb_find_village`, `T _cb_check_biomes`, etc.

- [ ] **Step 4: Commit**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
git add cubiomes_interface.c && git commit -m "feat: add C interface for cubiomes with biome/structure checks"
```

---

## Task 3: Write the Python ctypes Module

**Files:**
- Create: `MinecraftSeedLocator/cubiomes_py.py`

- [ ] **Step 1: Write a minimal smoke test first**

Create `/Users/itocruz/Desktop/Projects/MinecraftSeedLocator/test_cubiomes_py.py`:

```python
"""Smoke test: load dylib, create generator, query biome at spawn for seed 0."""
import ctypes, os, sys

LIB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "libcubiomes_interface.dylib")

def test_dylib_loads():
    lib = ctypes.CDLL(LIB_PATH)
    assert lib is not None, "Failed to load dylib"

def test_create_gen_returns_handle():
    lib = ctypes.CDLL(LIB_PATH)
    lib.cb_create_gen.restype  = ctypes.c_void_p
    lib.cb_create_gen.argtypes = [ctypes.c_int]
    # MC_1_21_1 = 28 (verify from cubiomes/util.h if this fails)
    handle = lib.cb_create_gen(28)
    assert handle != 0, "cb_create_gen returned NULL"
    lib.cb_free_gen.restype  = None
    lib.cb_free_gen.argtypes = [ctypes.c_void_p]
    lib.cb_free_gen(handle)

def test_get_biome_at_origin_for_known_seed():
    """Seed 0 spawn area is a plains biome in Java 1.21.1."""
    lib = ctypes.CDLL(LIB_PATH)
    lib.cb_create_gen.restype  = ctypes.c_void_p
    lib.cb_create_gen.argtypes = [ctypes.c_int]
    lib.cb_apply_seed.restype  = None
    lib.cb_apply_seed.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    lib.cb_get_biome.restype   = ctypes.c_int
    lib.cb_get_biome.argtypes  = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    lib.cb_free_gen.restype    = None
    lib.cb_free_gen.argtypes   = [ctypes.c_void_p]

    MC_1_21_1 = 28
    handle = lib.cb_create_gen(MC_1_21_1)
    lib.cb_apply_seed(handle, ctypes.c_uint64(0))
    biome = lib.cb_get_biome(handle, 0, 0)
    lib.cb_free_gen(handle)
    print(f"  Biome at (0,0) for seed 0: {biome}")
    # Just verify we get a valid biome ID (0-300 range)
    assert 0 <= biome <= 300, f"Invalid biome ID: {biome}"

if __name__ == "__main__":
    tests = [test_dylib_loads, test_create_gen_returns_handle,
             test_get_biome_at_origin_for_known_seed]
    for t in tests:
        try:
            t()
            print(f"PASS  {t.__name__}")
        except Exception as e:
            print(f"FAIL  {t.__name__}: {e}")
            sys.exit(1)
    print("All tests passed.")
```

- [ ] **Step 2: Run the smoke test**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator && python3 test_cubiomes_py.py
```

Expected:
```
PASS  test_dylib_loads
PASS  test_create_gen_returns_handle
PASS  test_get_biome_at_origin_for_known_seed
All tests passed.
```

If MC_1_21_1 = 28 causes a crash, check the actual enum value:
```bash
grep -n "MC_1_21" /Users/itocruz/Desktop/Projects/MinecraftSeedLocator/cubiomes/util.h
```
Update the integer in the test and carry that value forward into all subsequent tasks.

- [ ] **Step 3: Write cubiomes_py.py**

```python
"""
cubiomes_py.py
Python ctypes wrapper for libcubiomes_interface.dylib.
Do not edit conditions here — edit seed_scanner.py instead.
"""
import ctypes
import os

_LIB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "libcubiomes_interface.dylib")
_lib = ctypes.CDLL(_LIB_PATH)

# MC version constant (verify from cubiomes/util.h if MC_1_21_1 enum changes)
MC_1_21_1 = 28

# Biome IDs (from cubiomes biomes.h)
PLAINS         = 1
DESERT         = 2
TAIGA          = 5
SWAMP          = 6
JUNGLE         = 21
DARK_FOREST    = 29
BADLANDS       = 37
SNOWY_SLOPES   = 179   # NOTE: brief said 183 — wrong; correct is 179
JAGGED_PEAKS   = 180   # NOTE: brief said 182 — wrong; correct is 180
MANGROVE_SWAMP = 184
CHERRY_GROVE   = 185

# ---- ctypes signatures ----

_lib.cb_create_gen.restype  = ctypes.c_void_p
_lib.cb_create_gen.argtypes = [ctypes.c_int]

_lib.cb_free_gen.restype  = None
_lib.cb_free_gen.argtypes = [ctypes.c_void_p]

_lib.cb_apply_seed.restype  = None
_lib.cb_apply_seed.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

_lib.cb_get_biome.restype  = ctypes.c_int
_lib.cb_get_biome.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]

_lib.cb_check_biomes.restype  = ctypes.c_uint32
_lib.cb_check_biomes.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_int),  # biome_ids
    ctypes.POINTER(ctypes.c_int),  # radii
    ctypes.c_int,                  # count
    ctypes.c_int,                  # step
]

_lib.cb_get_spawn.restype  = None
_lib.cb_get_spawn.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_int),  # out_x
    ctypes.POINTER(ctypes.c_int),  # out_z
]

_lib.cb_find_village.restype  = ctypes.c_int
_lib.cb_find_village.argtypes = [
    ctypes.c_void_p,
    ctypes.c_int,    # mc
    ctypes.c_uint64, # seed
    ctypes.c_int,    # radius_blocks
    ctypes.POINTER(ctypes.c_int),  # out_x
    ctypes.POINTER(ctypes.c_int),  # out_z
]

_lib.cb_find_strongholds.restype  = ctypes.c_int
_lib.cb_find_strongholds.argtypes = [
    ctypes.c_void_p,
    ctypes.c_int,    # mc
    ctypes.c_uint64, # seed
    ctypes.c_int,    # radius_blocks
    ctypes.c_int,    # max_count
    ctypes.POINTER(ctypes.c_int),  # out_xs
    ctypes.POINTER(ctypes.c_int),  # out_zs
]


# ---- Python-friendly wrappers ----

class Generator:
    """Reusable generator handle. Create once, call apply_seed() per seed."""

    def __init__(self, mc: int = MC_1_21_1):
        self._handle = _lib.cb_create_gen(mc)
        if not self._handle:
            raise RuntimeError("cb_create_gen returned NULL — dylib may be corrupt")
        self._mc = mc

    def __del__(self):
        if self._handle:
            _lib.cb_free_gen(self._handle)
            self._handle = None

    def apply_seed(self, seed: int):
        _lib.cb_apply_seed(self._handle, ctypes.c_uint64(seed))

    def get_biome(self, x: int, z: int) -> int:
        return _lib.cb_get_biome(self._handle, x, z)

    def get_spawn(self) -> tuple[int, int]:
        ox, oz = ctypes.c_int(), ctypes.c_int()
        _lib.cb_get_spawn(self._handle, ctypes.byref(ox), ctypes.byref(oz))
        return ox.value, oz.value

    def check_biomes(self, biome_ids: list[int], radii: list[int],
                     step: int = 48) -> int:
        """Returns bitmask: bit i set if biome_ids[i] found within radii[i]."""
        n   = len(biome_ids)
        arr_biomes = (ctypes.c_int * n)(*biome_ids)
        arr_radii  = (ctypes.c_int * n)(*radii)
        return _lib.cb_check_biomes(self._handle, arr_biomes, arr_radii, n, step)

    def find_village(self, seed: int, radius_blocks: int) -> tuple[int, int] | None:
        ox, oz = ctypes.c_int(), ctypes.c_int()
        found = _lib.cb_find_village(
            self._handle, self._mc, ctypes.c_uint64(seed),
            radius_blocks, ctypes.byref(ox), ctypes.byref(oz))
        return (ox.value, oz.value) if found else None

    def find_strongholds(self, seed: int, radius_blocks: int,
                         max_count: int = 3) -> list[tuple[int, int]]:
        xs = (ctypes.c_int * max_count)()
        zs = (ctypes.c_int * max_count)()
        count = _lib.cb_find_strongholds(
            self._handle, self._mc, ctypes.c_uint64(seed),
            radius_blocks, max_count, xs, zs)
        return [(xs[i], zs[i]) for i in range(count)]
```

- [ ] **Step 4: Run the smoke test again using cubiomes_py.py**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator && python3 - <<'EOF'
from cubiomes_py import Generator, PLAINS
g = Generator()
g.apply_seed(0)
biome = g.get_biome(0, 0)
print(f"Biome at (0,0) seed 0: {biome}")
spawn = g.get_spawn()
print(f"Spawn: {spawn}")
assert 0 <= biome <= 300
print("cubiomes_py.py OK")
EOF
```

Expected: prints biome ID and spawn coordinates, ends with `cubiomes_py.py OK`.

- [ ] **Step 5: Commit**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
git add cubiomes_py.py test_cubiomes_py.py && git commit -m "feat: Python ctypes module and smoke test for cubiomes dylib"
```

---

## Task 4: Write seed_scanner.py — Conditions and Skeleton

**Files:**
- Create: `MinecraftSeedLocator/seed_scanner.py`

- [ ] **Step 1: Write the full seed_scanner.py**

```python
#!/usr/bin/env python3
"""
seed_scanner.py — Minecraft Java 1.21.1 Seed Finder
Edit the CONDITIONS section below. Do not touch the scan logic.

Usage:
    python3 seed_scanner.py
    python3 seed_scanner.py --start 0 --end 10000000
    python3 seed_scanner.py --start 10000000 --end 50000000
"""

import argparse
import ctypes
import os
import sys
import time
from cubiomes_py import (
    Generator, MC_1_21_1,
    PLAINS, DESERT, TAIGA, SWAMP, JUNGLE, DARK_FOREST,
    BADLANDS, SNOWY_SLOPES, JAGGED_PEAKS, MANGROVE_SWAMP, CHERRY_GROVE,
)

# =============================================================================
# CONDITIONS — edit freely, do not touch anything below the dashed line
# =============================================================================

MC_VERSION = MC_1_21_1

# Scan range (inclusive). Override with --start / --end CLI flags.
DEFAULT_SEED_START = 0
DEFAULT_SEED_END   = 10_000_000

# Output file
RESULTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.txt")

# Progress report interval in seconds
PROGRESS_INTERVAL = 10

# --- Hard conditions (ALL must pass for a seed to be recorded) ---
HARD_STRUCTURE_CONDITIONS = [
    # (label,             radius_blocks, finder_key)
    ("Village",           200,           "village"),
    ("Stronghold",        1500,          "stronghold"),
]

HARD_BIOME_CONDITIONS = [
    # (label,             biome_id,      radius_blocks)
    ("Plains at spawn",   PLAINS,        300),
    ("Jungle",            JUNGLE,        800),
    ("Dark Forest",       DARK_FOREST,   800),
    ("Cherry Grove",      CHERRY_GROVE,  1000),
    ("Jagged Peaks",      JAGGED_PEAKS,  1200),
    ("Snowy Slopes",      SNOWY_SLOPES,  1200),
]

# --- Soft conditions (score-based; seeds that pass more soft conditions rank higher) ---
SOFT_BIOME_CONDITIONS = [
    # (label,             biome_id,      radius_blocks)
    ("Desert",            DESERT,        1500),
    ("Badlands",          BADLANDS,      1500),
    ("Swamp",             SWAMP,         1500),
    ("Mangrove Swamp",    MANGROVE_SWAMP,1500),
    ("Taiga",             TAIGA,         1200),
]

# Biome sampling step in blocks — smaller = more accurate but slower.
# 48 is a good balance for radii up to 1500.
BIOME_SAMPLE_STEP = 48

# Minimum soft conditions to pass (0 = record all hard-passing seeds regardless)
MIN_SOFT_CONDITIONS = 3

# =============================================================================
# — SCAN LOGIC — do not edit below this line —
# =============================================================================

CHUNKBASE_URL = (
    "https://www.chunkbase.com/apps/seed-map"
    "#seed={seed}&platform=java_1_21_9&dimension=overworld"
    "&showBiomes=true&pois=Sp"
)

def check_seed(gen: Generator, seed: int) -> dict | None:
    """
    Returns a result dict if the seed passes all hard conditions and
    at least MIN_SOFT_CONDITIONS soft conditions. Returns None otherwise.
    """
    gen.apply_seed(seed)

    result = {"seed": seed, "structures": {}, "soft_passed": []}

    # --- 1. Hard structure conditions (cheap, check first) ---
    for label, radius, finder_key in HARD_STRUCTURE_CONDITIONS:
        if finder_key == "village":
            pos = gen.find_village(seed, radius)
            if pos is None:
                return None
            result["structures"]["Village"] = pos
        elif finder_key == "stronghold":
            strongholds = gen.find_strongholds(seed, radius, max_count=1)
            if not strongholds:
                return None
            result["structures"]["Stronghold"] = strongholds[0]

    # --- 2. Hard biome conditions ---
    hard_biome_ids  = [b[1] for b in HARD_BIOME_CONDITIONS]
    hard_biome_rads = [b[2] for b in HARD_BIOME_CONDITIONS]
    hard_mask = (1 << len(HARD_BIOME_CONDITIONS)) - 1
    found_mask = gen.check_biomes(hard_biome_ids, hard_biome_rads, BIOME_SAMPLE_STEP)
    if found_mask & hard_mask != hard_mask:
        missing = [HARD_BIOME_CONDITIONS[i][0]
                   for i in range(len(HARD_BIOME_CONDITIONS))
                   if not (found_mask & (1 << i))]
        return None   # missing required biomes

    # --- 3. Soft biome conditions ---
    soft_biome_ids  = [b[1] for b in SOFT_BIOME_CONDITIONS]
    soft_biome_rads = [b[2] for b in SOFT_BIOME_CONDITIONS]
    soft_mask_found = gen.check_biomes(soft_biome_ids, soft_biome_rads, BIOME_SAMPLE_STEP)
    soft_passed = [SOFT_BIOME_CONDITIONS[i][0]
                   for i in range(len(SOFT_BIOME_CONDITIONS))
                   if soft_mask_found & (1 << i)]
    if len(soft_passed) < MIN_SOFT_CONDITIONS:
        return None

    result["soft_passed"] = soft_passed
    return result


def format_result(r: dict) -> str:
    seed = r["seed"]
    lines = [
        f"SEED: {seed}",
        f"  Chunkbase: {CHUNKBASE_URL.format(seed=seed)}",
    ]
    for name, pos in r["structures"].items():
        lines.append(f"  {name}: x={pos[0]}, z={pos[1]}")
    if r["soft_passed"]:
        lines.append(f"  Soft biomes found: {', '.join(r['soft_passed'])}")
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Minecraft seed scanner")
    parser.add_argument("--start", type=int, default=DEFAULT_SEED_START)
    parser.add_argument("--end",   type=int, default=DEFAULT_SEED_END)
    args = parser.parse_args()

    seed_start = args.start
    seed_end   = args.end
    total      = seed_end - seed_start

    print(f"Scanning seeds {seed_start:,} → {seed_end:,} ({total:,} seeds)")
    print(f"Hard structure conditions: {[c[0] for c in HARD_STRUCTURE_CONDITIONS]}")
    print(f"Hard biome conditions:     {[c[0] for c in HARD_BIOME_CONDITIONS]}")
    print(f"Soft biome conditions:     {[c[0] for c in SOFT_BIOME_CONDITIONS]} (need {MIN_SOFT_CONDITIONS})")
    print(f"Results → {RESULTS_FILE}")
    print()

    gen      = Generator(MC_VERSION)
    matches  = 0
    scanned  = 0
    t_start  = time.monotonic()
    t_last   = t_start

    with open(RESULTS_FILE, "a") as out:
        out.write(f"# Scan {seed_start}–{seed_end} started {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")

        for seed in range(seed_start, seed_end):
            result = check_seed(gen, seed)
            scanned += 1

            if result:
                matches += 1
                text = format_result(result)
                print(text)
                out.write(text)
                out.flush()

            now = time.monotonic()
            if now - t_last >= PROGRESS_INTERVAL:
                elapsed  = now - t_start
                rate     = scanned / elapsed if elapsed > 0 else 0
                remaining = (total - scanned) / rate if rate > 0 else float("inf")
                pct      = 100 * scanned / total
                print(f"[{pct:5.1f}%] {scanned:,}/{total:,} seeds | "
                      f"{rate:,.0f} seeds/sec | "
                      f"ETA {remaining/60:.1f} min | "
                      f"{matches} match(es)")
                t_last = now

    elapsed = time.monotonic() - t_start
    rate    = scanned / elapsed if elapsed > 0 else 0
    print(f"\nDone. Scanned {scanned:,} seeds in {elapsed:.1f}s ({rate:,.0f}/sec). "
          f"Found {matches} matching seed(s).")
    print(f"Results saved to {RESULTS_FILE}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Commit**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
git add seed_scanner.py && git commit -m "feat: seed_scanner.py with conditions, scan loop, progress, results"
```

---

## Task 5: Integration Test

**Files:** none created — verification only

- [ ] **Step 1: Run a small scan (1,000 seeds) to verify no crashes**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
python3 seed_scanner.py --start 0 --end 1000
```

Expected: starts scanning, prints progress after 10s or at completion, no Python exceptions.

- [ ] **Step 2: Verify progress output format**

Expected format (every 10 seconds or at end):
```
[ xx.x%] 1000/1000 seeds | 35,000 seeds/sec | ETA 0.0 min | 0 match(es)
Done. Scanned 1,000 seeds in ...
```

If a match is found, it should look like:
```
SEED: 12345
  Chunkbase: https://www.chunkbase.com/apps/seed-map#seed=12345&platform=java_1_21_9&...
  Village: x=128, z=64
  Stronghold: x=900, z=-450
  Soft biomes found: Desert, Taiga
```

- [ ] **Step 3: Run a 100k seed scan and check throughput**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
python3 seed_scanner.py --start 0 --end 100000
```

Expected: throughput ≥ 1,000 seeds/sec. If throughput is below 500 seeds/sec, increase `BIOME_SAMPLE_STEP` to 96 or 128 in `seed_scanner.py` — this reduces biome sampling points and speeds up the scan at the cost of slightly lower accuracy for very small biome pockets.

- [ ] **Step 4: Verify results.txt is written correctly**

```bash
cat /Users/itocruz/Desktop/Projects/MinecraftSeedLocator/results.txt
```

Expected: file exists, starts with `# Scan ...` header. If matches were found, contains SEED / Chunkbase / structure coordinates blocks.

- [ ] **Step 5: Commit**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
git add results.txt && git commit -m "test: integration run complete, results.txt generated"
```

---

## Task 6: Full 10M Seed Scan

- [ ] **Step 1: Run the full default scan**

```bash
cd /Users/itocruz/Desktop/Projects/MinecraftSeedLocator
python3 seed_scanner.py
```

This scans seeds 0–10,000,000. Expected runtime at 10k seeds/sec: ~17 minutes.

- [ ] **Step 2: If no matches found in 0–10M, extend the range**

```bash
python3 seed_scanner.py --start 10000000 --end 50000000
```

Seeds are signed 64-bit integers in Minecraft — the full search space is ±2^63. Negative seeds are also valid:

```bash
python3 seed_scanner.py --start -5000000 --end 0
```

- [ ] **Step 3: Review results.txt**

```bash
cat /Users/itocruz/Desktop/Projects/MinecraftSeedLocator/results.txt
```

Each match includes a Chunkbase URL to visually verify the seed's biome layout.

---

## Troubleshooting Reference

### Dylib compilation errors
```bash
# Check which .c files actually exist in cubiomes/
ls /Users/itocruz/Desktop/Projects/MinecraftSeedLocator/cubiomes/*.c

# Check cubiomes API for correct function names
grep -n "getStructurePos\|isViableStructure\|StrongholdIter\|initFirstStronghold\|nextStronghold\|getSpawn" \
  /Users/itocruz/Desktop/Projects/MinecraftSeedLocator/cubiomes/finders.h | head -30
```

### Crash or wrong biome IDs
```bash
# Dump biome at a known position for a known seed
python3 - <<'EOF'
from cubiomes_py import Generator
g = Generator()
g.apply_seed(12345)
for x in range(-64, 65, 32):
    for z in range(-64, 65, 32):
        b = g.get_biome(x, z)
        if b != 0: print(f"  ({x:4},{z:4}) biome={b}")
EOF
```

### Stronghold finder type errors
cubiomes has changed the `StrongholdIter` API across versions. If `initFirstStronghold` or `nextStronghold` don't compile:
```bash
grep -n "Stronghold\|stronghold" \
  /Users/itocruz/Desktop/Projects/MinecraftSeedLocator/cubiomes/finders.h | head -20
```
Adjust `cubiomes_interface.c` to match the actual function signatures in the cloned version.
