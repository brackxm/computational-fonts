; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Virtual pointer mode reconstitutes the original label address before dispatch.
define i32 @indirect_label_bits(i32 %value,i1 %choose){
 %a=ptrtoint ptr blockaddress(@indirect_label_bits,%add) to i64
 %b=ptrtoint ptr blockaddress(@indirect_label_bits,%bitxor) to i64
 %bits=select i1 %choose,i64 %a,i64 %b
 %tagged=xor i64 %bits,3
 %restored=xor i64 %tagged,3
 %target=inttoptr i64 %restored to ptr
 indirectbr ptr %target,[label %add,label %bitxor]
add:
 %x=add i32 %value,7
 ret i32 %x
bitxor:
 %y=xor i32 %value,5
 ret i32 %y
}
