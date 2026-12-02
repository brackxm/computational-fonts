// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
package main

func main() {}

// Each word holds four signed 16-bit temperatures in tenths of a degree,
// starting at its least significant bits. Each result byte is one column,
// starting at the left. Within a byte, bit 0 is the top row.
//
//export run
func sparkline(first, last uint64) uint64 {
	previous := temperatureRow(int16(first))
	var pixels uint64
	for column := uint(0); column < 8; column++ {
		row := temperatureRow(int16(first))
		top, bottom := min(row, previous), max(row, previous)
		// Fill the inclusive span from the preceding row to the current row.
		span := uint8(0xff) << top & (uint8(0xff) >> (7 - bottom))
		pixels |= uint64(span) << (column * 8)
		previous = row
		first, last = first>>16|last<<48, last>>16
	}
	return pixels
}

func temperatureRow(tenths int16) uint {
	clamped := min(max(tenths, -200), 500)
	return uint(7 - (int32(clamped)+250)/100)
}
