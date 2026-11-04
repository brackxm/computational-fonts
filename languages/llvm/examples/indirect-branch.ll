; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Function-local block addresses with SSA joins and bounded backward edges.
define i32 @indirect_phi(i32 %x,i32 %y,i1 %choose){
 br i1 %choose,label %left,label %right
left:br label %join
right:br label %join
join:
 %target=phi ptr [blockaddress(@indirect_phi,%add),%left],[blockaddress(@indirect_phi,%bitxor),%right]
 %value=phi i32 [%x,%left],[%y,%right]
 indirectbr ptr %target,[label %add,label %bitxor]
add:
 %a=add i32 %value,7
 ret i32 %a
bitxor:
 %b=xor i32 %value,5
 ret i32 %b
}
define i32 @indirect_loop(i32 %count){
 br label %loop
loop:
 %index=phi i32 [0,%0],[%next,%step]
 %sum=phi i32 [0,%0],[%added,%step]
 %more=icmp ult i32 %index,%count
 %target=select i1 %more,ptr blockaddress(@indirect_loop,%step),ptr blockaddress(@indirect_loop,%done)
 indirectbr ptr %target,[label %step,label %done]
step:
 %added=add i32 %sum,%index
 %next=add i32 %index,1
 indirectbr ptr blockaddress(@indirect_loop,%loop),[label %loop]
done:ret i32 %sum
}
