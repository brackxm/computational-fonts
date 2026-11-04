# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Retain a serialized layout's header bytes when all lookups use extensions."""
import struct


def original_headers(data, writer, tag):
    """Return a validated header prefix and original extension locations.

    Only version-1 layouts without feature parameters participate. Every
    script, language, feature, lookup and extension header must precede all
    extension payloads. Unsupported layouts retain their existing encoding.
    """
    extension_type = {'GSUB': 7, 'GPOS': 9}.get(tag)
    if extension_type is None:
        return None

    def u16(at):
        return struct.unpack_from('>H', data, at)[0]

    def u32(at):
        return struct.unpack_from('>I', data, at)[0]

    try:
        if u32(0) != 0x00010000:
            return None
        lookup_nodes = [item.subWriter for item in writer.items
                        if hasattr(item, 'subWriter') and
                        getattr(item.subWriter, 'name', None) == 'LookupList']
        if len(lookup_nodes) != 1:
            return None
        lookups = [item.subWriter for item in lookup_nodes[0].items
                   if hasattr(item, 'subWriter')]
        lookup_at = u16(8)
        if not lookup_at or u16(lookup_at) != len(lookups) or not lookups:
            return None
        spans = [(0, 10), (lookup_at, 2+2*len(lookups))]
        locations, targets, owners = {}, [], {}
        for lookup_index, lookup in enumerate(lookups):
            at = lookup_at+u16(lookup_at+2+2*lookup_index)
            if u16(at) != extension_type:
                return None
            children = [item.subWriter for item in lookup.items
                        if hasattr(item, 'subWriter')]
            count = u16(at+4)
            if count != len(children):
                return None
            spans.append((at, 6+2*count+(2 if u16(at+2) & 16 else 0)))
            for child_index, child in enumerate(children):
                position = at+u16(at+6+2*child_index)
                if (not hasattr(child, 'Extension') or u16(position) != 1 or
                        b''.join(item for item in child.items if isinstance(item, bytes))
                        != data[position:position+4]):
                    return None
                if position in owners and owners[position] != child:
                    return None
                owners[position] = child
                locations.setdefault(id(child), set()).add(position)
                spans.append((position, 8))
                targets.append(position+u32(position+4))
        if not targets:
            return None
        end = min(targets)
        if (any(target >= len(data) for target in targets) or
                any(start < 0 or start+size > end for start, size in spans)):
            return None

        def fits(start, size):
            return 0 < start and start+size <= end

        def language(at):
            return fits(at, 6) and u16(at) == 0 and fits(at, 6+2*u16(at+4))

        script_at, feature_at = u16(4), u16(6)
        if not fits(script_at, 2) or not fits(feature_at, 2):
            return None
        if not fits(script_at, 2+6*u16(script_at)):
            return None
        for script_index in range(u16(script_at)):
            at = script_at+u16(script_at+6+6*script_index)
            if not fits(at, 4) or not fits(at, 4+6*u16(at+2)):
                return None
            if u16(at) and not language(at+u16(at)):
                return None
            for language_index in range(u16(at+2)):
                if not language(at+u16(at+8+6*language_index)):
                    return None
        if not fits(feature_at, 2+6*u16(feature_at)):
            return None
        for index in range(u16(feature_at)):
            at = feature_at+u16(feature_at+6+6*index)
            if not fits(at, 4) or u16(at) or not fits(at, 4+2*u16(at+2)):
                return None
        return bytearray(data[:end]), locations
    except struct.error:
        return None
