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
import os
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

# --- Soft conditions (score-based; seeds that pass more rank higher) ---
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
BIOME_SAMPLE_STEP = 96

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
    gen.apply_seed(seed)
    result = {"seed": seed, "structures": {}, "soft_passed": []}

    # 1. Hard structure conditions (cheap, check first for early exit)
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

    # 2. Hard biome conditions
    hard_biome_ids  = [b[1] for b in HARD_BIOME_CONDITIONS]
    hard_biome_rads = [b[2] for b in HARD_BIOME_CONDITIONS]
    hard_mask = (1 << len(HARD_BIOME_CONDITIONS)) - 1
    found_mask = gen.check_biomes(hard_biome_ids, hard_biome_rads, BIOME_SAMPLE_STEP)
    if found_mask & hard_mask != hard_mask:
        return None

    # 3. Soft biome conditions
    soft_biome_ids  = [b[1] for b in SOFT_BIOME_CONDITIONS]
    soft_biome_rads = [b[2] for b in SOFT_BIOME_CONDITIONS]
    soft_found = gen.check_biomes(soft_biome_ids, soft_biome_rads, BIOME_SAMPLE_STEP)
    soft_passed = [SOFT_BIOME_CONDITIONS[i][0]
                   for i in range(len(SOFT_BIOME_CONDITIONS))
                   if soft_found & (1 << i)]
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
    print(f"Hard structures: {[c[0] for c in HARD_STRUCTURE_CONDITIONS]}")
    print(f"Hard biomes:     {[c[0] for c in HARD_BIOME_CONDITIONS]}")
    print(f"Soft biomes:     {[c[0] for c in SOFT_BIOME_CONDITIONS]} (need {MIN_SOFT_CONDITIONS})")
    print(f"Results → {RESULTS_FILE}")
    print()

    gen     = Generator(MC_VERSION)
    matches = 0
    scanned = 0
    t_start = time.monotonic()
    t_last  = t_start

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
                elapsed   = now - t_start
                rate      = scanned / elapsed if elapsed > 0 else 0
                remaining = (total - scanned) / rate if rate > 0 else float("inf")
                pct       = 100 * scanned / total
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
