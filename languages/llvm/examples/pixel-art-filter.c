// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Each lane is one RGBA pixel, with red in the least significant byte.
typedef unsigned int RgbaTile __attribute__((ext_vector_type(16)));

RgbaTile pixel_art_filter(RgbaTile pixels, unsigned int threshold, unsigned int tint) {
    RgbaTile red = pixels & 255;
    RgbaTile green = (pixels >> 8) & 255;
    RgbaTile blue = (pixels >> 16) & 255;
    RgbaTile luma = (77 * red + 150 * green + 29 * blue + 128) >> 8;
    RgbaTile gray = luma | (luma << 8) | (luma << 16);
    RgbaTile color = luma >= (threshold & 255) ? tint & 0x00ffffff : gray;
    return (pixels & 0xff000000) | color;
}
