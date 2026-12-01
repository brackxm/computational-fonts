// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
typedef unsigned char Runs __attribute__((ext_vector_type(16)));
typedef unsigned int Rgba;
typedef struct { unsigned int status; Rgba pixels[16]; } Sprite;

enum DecodeStatus {
    DECODE_OK,
    TOO_MANY_RUNS,
    ZERO_LENGTH,
    INVALID_COLOR,
    TOO_SHORT,
    TOO_LONG,
};

// Each lane is one RGBA pixel, with red in the least significant byte.
static const Rgba palette[] = {
    0x00000000, 0xff804755, 0xff8065dc, 0xff62bbff,
    0xffbff2ff, 0xff79622d, 0xffbbc867, 0xff956854,
};

Sprite sprite_decode(Runs runs, unsigned int count) {
    const Runs lanes = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
    Runs colors = {0};
    unsigned char end = 0;
    unsigned int zero_length = 0, invalid_color = 0;

#pragma clang loop unroll(full)
    for (unsigned int i = 0; i < 16; ++i) {
        unsigned char run = runs[i];
        unsigned char color = run & 15;
        unsigned int active = i < count;
        unsigned char length = active ? run >> 4 : 0;
        zero_length |= active && length == 0;
        invalid_color |= active && color > 7;

        // Paint from this run's start to the end of the tile. The next run
        // overwrites later pixels. On success all unused slots start at 16.
        colors = lanes >= end ? color & 7 : colors;
        end += length;  // At most 16 runs of 15 pixels fit in one byte.
    }

    Sprite sprite = {0};
    sprite.status = count > 16 ? TOO_MANY_RUNS : zero_length ? ZERO_LENGTH :
                    invalid_color ? INVALID_COLOR : end < 16 ? TOO_SHORT :
                    end > 16 ? TOO_LONG : DECODE_OK;
    if (sprite.status == DECODE_OK) {
#pragma clang loop unroll(full)
        for (unsigned int i = 0; i < 16; ++i)
            sprite.pixels[i] = palette[colors[i]];
    }
    return sprite;
}
