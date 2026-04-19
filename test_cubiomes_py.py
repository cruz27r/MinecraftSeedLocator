"""Smoke test: load dylib, create generator, query biome."""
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
    MC_1_21_1 = 26
    handle = lib.cb_create_gen(MC_1_21_1)
    assert handle != 0, "cb_create_gen returned NULL"
    lib.cb_free_gen.restype  = None
    lib.cb_free_gen.argtypes = [ctypes.c_void_p]
    lib.cb_free_gen(handle)

def test_get_biome_at_origin_for_known_seed():
    lib = ctypes.CDLL(LIB_PATH)
    lib.cb_create_gen.restype  = ctypes.c_void_p
    lib.cb_create_gen.argtypes = [ctypes.c_int]
    lib.cb_apply_seed.restype  = None
    lib.cb_apply_seed.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    lib.cb_get_biome.restype   = ctypes.c_int
    lib.cb_get_biome.argtypes  = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    lib.cb_free_gen.restype    = None
    lib.cb_free_gen.argtypes   = [ctypes.c_void_p]

    MC_1_21_1 = 26
    handle = lib.cb_create_gen(MC_1_21_1)
    lib.cb_apply_seed(handle, ctypes.c_uint64(0))
    biome = lib.cb_get_biome(handle, 0, 0)
    lib.cb_free_gen(handle)
    print(f"  Biome at (0,0) for seed 0: {biome}")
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
