; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define internal nofpclass(inf) <2 x half> @checked(<2 x half> nofpclass(nan) %value) {
  ret <2 x half> %value
}

define internal <2 x half> @unchecked(<2 x half> %value) {
  ret <2 x half> %value
}

define half @half_nofpclass(<2 x half> %values, i1 %check, i1 %lane, i1 %require_defined) {
entry:
  %target = select i1 %check, ptr @checked, ptr @unchecked
  br i1 %require_defined, label %defined, label %plain

defined:
  %checked_result = call noundef nofpclass(nzero) <2 x half> %target(<2 x half> noundef %values)
  %checked_lane = extractelement <2 x half> %checked_result, i1 %lane
  ret half %checked_lane

plain:
  %result = call nofpclass(nzero) <2 x half> %target(<2 x half> %values)
  %selected = extractelement <2 x half> %result, i1 %lane
  ret half %selected
}
