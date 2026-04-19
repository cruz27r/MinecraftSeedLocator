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

# MC version constant (from cubiomes/biomes.h — verified as 26 for MC_1_21_1)
MC_1_21_1 = 26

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
        n = len(biome_ids)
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
