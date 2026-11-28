// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

typedef __SIZE_TYPE__ size_t;
extern size_t strspn(const char *, const char *);
extern size_t strcspn(const char *, const char *);
extern char *strpbrk(const char *, const char *);

// Pack the two prefix lengths and the one-based match position into bytes.
unsigned string_spans(unsigned octets) {
    char text[3] = {(char)octets, (char)(octets >> 8), '\0'};
    size_t accepted = strspn(text, "ab");
    size_t before = strcspn(text, "bX");
    const char *match = strpbrk(text, "bX");
    unsigned position = match == text ? 1 : match == text + 1 ? 2 : 0;
    return (unsigned)accepted | ((unsigned)before << 8) | (position << 16);
}
