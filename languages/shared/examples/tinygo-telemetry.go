// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
package main

func main() {}

// Each argument contains four frame bytes in little-endian order.
// The result holds status, CRC-8, temperature, humidity, and sequence, from low
// to high bits. Temperature is a signed 16-bit count of tenths of a degree.
//
//export run
func decodeTelemetry(a, b, c uint32) uint64 {
	frame := [12]byte{
		byte(a), byte(a >> 8), byte(a >> 16), byte(a >> 24),
		byte(b), byte(b >> 8), byte(b >> 16), byte(b >> 24),
		byte(c), byte(c >> 8), byte(c >> 16), byte(c >> 24),
	}

	var crc byte
	for _, value := range frame[:11] {
		crc ^= value
		for bit := 0; bit < 8; bit++ {
			// A byte mask keeps the CRC bitwise in TinyGo's optimized IR.
			crc = crc<<1 ^ (-(crc >> 7) & 0x07)
		}
	}

	humidity := littleEndian16(frame[7], frame[8])
	var status uint64
	switch {
	case frame[0] != 0xa5:
		status = 1
	case frame[11] != crc:
		status = 2
	case frame[1]>>4 != 1:
		status = 3
	case frame[1]&0x0c != 0:
		status = 4
	case humidity > 1000:
		status = 5
	}
	result := uint64(crc)<<8 | status
	if status != 0 {
		return result
	}
	temperature := littleEndian16(frame[5], frame[6])
	sequence := littleEndian16(frame[3], frame[4])
	return result | uint64(temperature)<<16 | uint64(humidity)<<32 | uint64(sequence)<<48
}

func littleEndian16(low, high byte) uint16 {
	return uint16(low) | uint16(high)<<8
}
