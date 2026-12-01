// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
typedef struct {
    unsigned int status, checksum, flags, sensor, sequence;
    int temperature;
    unsigned int humidity, voltage;
} Telemetry;

enum DecodeStatus {
    DECODE_OK,
    INVALID_MARKER,
    INVALID_CHECKSUM,
    UNSUPPORTED_VERSION,
    RESERVED_FLAGS,
    INVALID_HUMIDITY,
};

static unsigned int little_endian16(unsigned char low, unsigned char high) {
    return (unsigned int)low | (unsigned int)high << 8;
}

Telemetry telemetry_decode(unsigned int word0, unsigned int word1, unsigned int word2) {
    const unsigned char frame[12] = {
        word0, word0 >> 8, word0 >> 16, word0 >> 24,
        word1, word1 >> 8, word1 >> 16, word1 >> 24,
        word2, word2 >> 8, word2 >> 16, word2 >> 24,
    };

    // CRC-8 over bytes 0–10, MSB first, with polynomial 0x07 and initial value zero.
    unsigned char crc = 0;
#pragma clang loop unroll(full)
    for (unsigned int i = 0; i < 11; ++i) {
        crc ^= frame[i];
#pragma clang loop unroll(full)
        for (unsigned int bit = 0; bit < 8; ++bit)
            crc = (crc << 1) ^ (crc & 0x80 ? 0x07 : 0);
    }

    const unsigned int humidity = little_endian16(frame[7], frame[8]);
    Telemetry result = {0};
    result.checksum = crc;
    result.status = frame[0] != 0xa5 ? INVALID_MARKER :
                    crc != frame[11] ? INVALID_CHECKSUM :
                    frame[1] >> 4 != 1 ? UNSUPPORTED_VERSION :
                    frame[1] & 0x0c ? RESERVED_FLAGS :
                    humidity > 1000 ? INVALID_HUMIDITY : DECODE_OK;
    if (result.status == DECODE_OK) {
        const int temperature = little_endian16(frame[5], frame[6]);
        result.flags = frame[1] & 3;
        result.sensor = frame[2];
        result.sequence = little_endian16(frame[3], frame[4]);
        result.temperature = temperature - (temperature & 0x8000 ? 65536 : 0);
        result.humidity = humidity;
        result.voltage = little_endian16(frame[9], frame[10]);
    }
    return result;
}
