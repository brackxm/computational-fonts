// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

typedef __SIZE_TYPE__ size_t;
extern void *memrchr(const void *, int, size_t);
extern char *strchrnul(const char *, int);
extern char *strstr(const char *, const char *);
extern void *memmem(const void *, size_t, const void *, size_t);

static unsigned position(const char *base, const void *match) {
    return match ? (unsigned)((const char *)match - base) + 1 : 0;
}

unsigned substring_search(unsigned bytes, unsigned needle_bytes, unsigned query) {
    char text[5] = {(char)bytes, (char)(bytes >> 8),
                    (char)(bytes >> 16), (char)(bytes >> 24), '\0'};
    char needle[2] = {(char)needle_bytes, (char)(needle_bytes >> 8)};
    unsigned last_byte = position(text, memrchr(text, (int)query, 4));
    unsigned first_byte = position(text, strchrnul(text, (int)query));
    unsigned substring = position(text, strstr(text, "ab"));
    unsigned subsequence = position(text, memmem(text, 4, needle, 2));
    return last_byte | (first_byte << 8) | (substring << 16) | (subsequence << 24);
}
