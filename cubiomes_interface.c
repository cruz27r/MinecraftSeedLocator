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

int cb_get_biome(void *handle, int x, int z) {
    Generator *g = (Generator*) handle;
    /* 1.18+ uses 3D biomes; y=63 gives surface biome */
    return getBiomeAt(g, 1, x, 63, z);
}

/* Batch biome check.
 * Returns bitmask: bit i set if biome_ids[i] found within radii[i] of origin.
 */
uint32_t cb_check_biomes(void *handle, const int *biome_ids, const int *radii,
                          int count, int step) {
    uint32_t found = 0;
    uint32_t all   = (count >= 32) ? 0xFFFFFFFF : ((1u << count) - 1);

    int max_r = 0;
    for (int i = 0; i < count; i++)
        if (radii[i] > max_r) max_r = radii[i];

    for (int x = -max_r; x <= max_r; x += step) {
        for (int z = -max_r; z <= max_r; z += step) {
            if (found == all) return found;
            int biome = cb_get_biome(handle, x, z);
            for (int i = 0; i < count; i++) {
                if (found & (1u << i)) continue;
                if (biome != biome_ids[i]) continue;
                int r = radii[i];
                if ((long long)x*x + (long long)z*z <= (long long)r*r)
                    found |= (1u << i);
            }
        }
    }
    return found;
}

/* Batch biome check around an arbitrary center point. */
uint32_t cb_check_biomes_centered(void *handle, const int *biome_ids, const int *radii,
                                  int count, int step, int center_x, int center_z) {
    uint32_t found = 0;
    uint32_t all   = (count >= 32) ? 0xFFFFFFFF : ((1u << count) - 1);

    int max_r = 0;
    for (int i = 0; i < count; i++)
        if (radii[i] > max_r) max_r = radii[i];

    for (int x = -max_r; x <= max_r; x += step) {
        for (int z = -max_r; z <= max_r; z += step) {
            if (found == all) return found;
            int biome = cb_get_biome(handle, center_x + x, center_z + z);
            for (int i = 0; i < count; i++) {
                if (found & (1u << i)) continue;
                if (biome != biome_ids[i]) continue;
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
    /* getSpawn signature: Pos getSpawn(const Generator *g) */
    Pos spawn = getSpawn(g);
    *out_x = spawn.x;
    *out_z = spawn.z;
}

/* ---- Village finder ---- */

int cb_find_village(void *handle, int mc, uint64_t seed,
                    int radius_blocks, int *out_x, int *out_z) {
    /* Village region size in 1.21 is 34 chunks = 544 blocks */
    int reg_range = (radius_blocks / 544) + 2;

    for (int rx = -reg_range; rx <= reg_range; rx++) {
        for (int rz = -reg_range; rz <= reg_range; rz++) {
            Pos p;
            /* getStructurePos(int type, int mc, uint64_t seed, int regX, int regZ, Pos *pos) */
            if (!getStructurePos(Village, mc, seed, rx, rz, &p))
                continue;
            long long dx = p.x, dz = p.z;
            if (dx*dx + dz*dz > (long long)radius_blocks * radius_blocks)
                continue;
            Generator *g = (Generator*) handle;
            /* isViableStructurePos(int structType, Generator *g, int blockX, int blockZ, uint32_t flags) */
            if (!isViableStructurePos(Village, g, p.x, p.z, 0))
                continue;
            *out_x = p.x;
            *out_z = p.z;
            return 1;
        }
    }
    return 0;
}

/* ---- Generic structure finder ---- */

int cb_find_structures(void *handle, int mc, uint64_t seed,
                       int structure_type, int radius_blocks, int max_count,
                       int *out_xs, int *out_zs) {
    StructureConfig sconf;
    Generator *g = (Generator*) handle;
    int found = 0;

    if (!getStructureConfig(structure_type, mc, &sconf))
        return 0;

    int region_blocks = sconf.regionSize * 16;
    int reg_range = (radius_blocks / region_blocks) + 2;

    for (int rx = -reg_range; rx <= reg_range && found < max_count; rx++) {
        for (int rz = -reg_range; rz <= reg_range && found < max_count; rz++) {
            Pos p;
            if (!getStructurePos(structure_type, mc, seed, rx, rz, &p))
                continue;
            long long dx = p.x, dz = p.z;
            if (dx*dx + dz*dz > (long long) radius_blocks * radius_blocks)
                continue;
            if (!isViableStructurePos(structure_type, g, p.x, p.z, 0))
                continue;
            out_xs[found] = p.x;
            out_zs[found] = p.z;
            found++;
        }
    }

    return found;
}

/* ---- Stronghold finder ---- */

int cb_find_strongholds(void *handle, int mc, uint64_t seed,
                         int radius_blocks, int max_count,
                         int *out_xs, int *out_zs) {
    /* StrongholdIter type with initFirstStronghold / nextStronghold */
    StrongholdIter shi;
    Generator *g = (Generator*) handle;
    initFirstStronghold(&shi, mc, seed);
    int found = 0;
    while (found < max_count && nextStronghold(&shi, g) > 0) {
        Pos p = shi.pos;
        long long dx = p.x, dz = p.z;
        if (dx*dx + dz*dz <= (long long)radius_blocks * radius_blocks) {
            out_xs[found] = p.x;
            out_zs[found] = p.z;
            found++;
        }
        if (dx*dx + dz*dz > (long long)(radius_blocks + 2000) * (radius_blocks + 2000))
            break;
    }
    return found;
}
