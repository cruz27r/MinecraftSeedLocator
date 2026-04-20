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
    BADLANDS, SNOWY_SLOPES, JAGGED_PEAKS, STONY_PEAKS,
    MANGROVE_SWAMP, CHERRY_GROVE, PALE_GARDEN, SNOWY_PLAINS,
    VILLAGE, DESERT_PYRAMID, JUNGLE_TEMPLE, SWAMP_HUT,
    MONUMENT, MANSION, ANCIENT_CITY, TRIAL_CHAMBERS,
)

# =============================================================================
# CONDITIONS — edit freely, do not touch anything below the dashed line
# =============================================================================

MC_VERSION = MC_1_21_1

# Scan range (inclusive). Override with --start / --end CLI flags.
DEFAULT_SEED_START = 0
DEFAULT_SEED_END   = 100_000

# Output file
RESULTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.txt")

# Progress report interval in seconds
PROGRESS_INTERVAL = 10

# --- Hard conditions (ALL must pass for a seed to be recorded) ---
# Only Village is a hard structure requirement — everything else is soft.
HARD_STRUCTURE_CONDITIONS = [
    # (label,       radius_blocks, structure_type, min_count, max_count)
    ("Village",     300,           VILLAGE,        1,         1),
]

# ALL 4 biomes must be within the SAME 300-block radius of spawn.
# This guarantees they are adjacent/touching near spawn — not spread out in opposite directions.
# If jungle, dark forest, and snowy peaks are all ≤300 blocks from plains spawn,
# they must share borders near that same point.
HARD_BIOME_CONDITIONS = [
    # (label,                       biome_id,     radius_blocks, center)
    ("Plains at spawn",             PLAINS,       80,            "spawn"),
    ("Jungle adjacent (≤300)",      JUNGLE,       300,           "spawn"),
    ("Dark Forest adjacent (≤300)", DARK_FOREST,  300,           "spawn"),
    ("Snowy Peaks adjacent (≤350)", JAGGED_PEAKS, 350,           "spawn"),
]

# --- Soft conditions — the more that pass, the better the seed ---
SOFT_STRUCTURE_CONDITIONS = [
    # (label,            radius_blocks, structure_type, min_count, max_count)
    ("Jungle Temple",    2500,          JUNGLE_TEMPLE,  1,         3),
    ("Ancient City",     3000,          ANCIENT_CITY,   1,         3),
    ("Mansion",          6000,          MANSION,        1,         2),
    ("Trial Chambers",   2500,          TRIAL_CHAMBERS, 1,         3),
    ("Desert Pyramid",   2500,          DESERT_PYRAMID, 1,         3),
    ("Monument",         3000,          MONUMENT,       1,         2),
]

SOFT_BIOME_CONDITIONS = [
    # (label,            biome_id,       radius_blocks, center)
    ("Snowy Slopes",     SNOWY_SLOPES,   600,           "spawn"),
    ("Stony Peaks",      STONY_PEAKS,    800,           "spawn"),
    ("Cherry Grove",     CHERRY_GROVE,   1200,          "spawn"),
    ("Desert",           DESERT,         2000,          "spawn"),
    ("Badlands",         BADLANDS,       2000,          "spawn"),
    ("Swamp",            SWAMP,          2000,          "spawn"),
    ("Mangrove Swamp",   MANGROVE_SWAMP, 2000,          "spawn"),
    ("Taiga",            TAIGA,          1500,          "spawn"),
    ("Pale Garden",      PALE_GARDEN,    2000,          "spawn"),
    ("Snowy Plains",     SNOWY_PLAINS,   1500,          "spawn"),
]

# Sampling step — 32 blocks catches small biome pockets in the tight 300-block intersection zone.
# Larger step misses biomes that only appear in narrow strips between others.
BIOME_SAMPLE_STEP = 32

# Need at least this many soft conditions (structures + biomes combined) to record.
MIN_SOFT_CONDITIONS = 3

# =============================================================================
# — SCAN LOGIC — do not edit below this line —
# =============================================================================

CHUNKBASE_URL = (
    "https://www.chunkbase.com/apps/seed-map"
    "#seed={seed}&platform=java_1_21_9&dimension=overworld"
    "&showBiomes=true&pois=Sp"
)


def check_biome_conditions(
    gen: Generator,
    conditions: list[tuple[str, int, int, str]],
    step: int,
    centers: dict[str, tuple[int, int]],
) -> tuple[int, list[str]]:
    found_mask = 0
    found_labels: list[str] = []

    grouped_indexes: dict[str, list[int]] = {}
    for index, (_, _, _, center_name) in enumerate(conditions):
        grouped_indexes.setdefault(center_name, []).append(index)

    for center_name, indexes in grouped_indexes.items():
        center_x, center_z = centers[center_name]
        center_found = (
            gen.check_biomes(
                [conditions[i][1] for i in indexes],
                [conditions[i][2] for i in indexes],
                step,
            )
            if center_name == "origin"
            else gen.check_biomes_centered(
                [conditions[i][1] for i in indexes],
                [conditions[i][2] for i in indexes],
                center_x,
                center_z,
                step,
            )
        )
        for bit, index in enumerate(indexes):
            if center_found & (1 << bit):
                found_mask |= 1 << index
                found_labels.append(conditions[index][0])

    return found_mask, found_labels


def check_seed(gen: Generator, seed: int) -> dict | None:
    gen.apply_seed(seed)
    spawn = gen.get_spawn()
    centers = {"origin": (0, 0), "spawn": spawn}
    result = {"seed": seed, "spawn": spawn, "structures": {}, "soft_passed": []}

    # 1. Hard structure conditions
    for label, radius, structure_type, min_count, max_count in HARD_STRUCTURE_CONDITIONS:
        positions = (
            [gen.find_village(seed, radius)]
            if structure_type == VILLAGE
            else gen.find_structures(structure_type, seed, radius, max_count=max_count)
        )
        positions = [pos for pos in positions if pos is not None]
        if len(positions) < min_count:
            return None
        result["structures"][label] = positions

    # 2. Hard biome conditions
    hard_mask = (1 << len(HARD_BIOME_CONDITIONS)) - 1
    found_mask, _ = check_biome_conditions(
        gen, HARD_BIOME_CONDITIONS, BIOME_SAMPLE_STEP, centers
    )
    if found_mask & hard_mask != hard_mask:
        return None

    # 3. Soft structure conditions
    soft_passed = []
    for label, radius, structure_type, min_count, max_count in SOFT_STRUCTURE_CONDITIONS:
        positions = gen.find_structures(structure_type, seed, radius, max_count=max_count)
        if len(positions) >= min_count:
            result["structures"][label] = positions
            soft_passed.append(label)

    # 4. Soft biome conditions
    _, soft_biomes = check_biome_conditions(
        gen, SOFT_BIOME_CONDITIONS, BIOME_SAMPLE_STEP, centers
    )
    soft_passed.extend(soft_biomes)

    if len(soft_passed) < MIN_SOFT_CONDITIONS:
        return None

    result["soft_passed"] = soft_passed
    return result


def format_result(r: dict) -> str:
    seed = r["seed"]
    lines = [
        f"SEED: {seed}",
        f"  Chunkbase: {CHUNKBASE_URL.format(seed=seed)}",
        f"  Spawn: x={r['spawn'][0]}, z={r['spawn'][1]}",
    ]
    for name, positions in r["structures"].items():
        for idx, pos in enumerate(positions, start=1):
            suffix = f" #{idx}" if len(positions) > 1 else ""
            lines.append(f"  {name}{suffix}: x={pos[0]}, z={pos[1]}")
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
    print(f"Soft structures: {[c[0] for c in SOFT_STRUCTURE_CONDITIONS]}")
    print(f"Soft biomes:     {[c[0] for c in SOFT_BIOME_CONDITIONS]} (need {MIN_SOFT_CONDITIONS} total soft)")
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
