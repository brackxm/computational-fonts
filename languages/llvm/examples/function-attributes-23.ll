; LLVM 23 function attributes and static call-graph metadata.
source_filename = "function-attributes-23.ll"

define i32 @filter_subnormal(i32 %bits) denormal_fpenv(positivezero) noipa nooutline !callgraph !0 {
  %value = bitcast i32 %bits to float
  %filtered = fadd float %value, 0.0
  %result = bitcast float %filtered to i32
  ret i32 %result
}

define i32 @identity(i32 %bits) !callgraph !0 {
  ret i32 %bits
}

define i32 @compute(i1 %filter, i32 %bits) {
  %target = select i1 %filter, ptr @filter_subnormal, ptr @identity
  %result = call i32 %target(i32 %bits) nooutline, !callee_type !1
  ret i32 %result
}

!0 = !{!"_ZTSFiiE.generalized"}
!1 = !{!0}
