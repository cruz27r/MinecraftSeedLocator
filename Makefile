# MinecraftSeedLocator/Makefile
CC      = clang
CFLAGS  = -O3 -arch arm64 -fPIC -Icubiomes
LDFLAGS = -shared -dynamiclib

SRCS    = cubiomes_interface.c \
          cubiomes/generator.c \
          cubiomes/biomes.c \
          cubiomes/biomenoise.c \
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
