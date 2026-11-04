; ModuleID = 'languages/llvm/examples/pointers.c'
source_filename = "languages/llvm/examples/pointers.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@callback_bits = internal unnamed_addr constant [2 x i64] [i64 ptrtoint (ptr @add_three to i64), i64 ptrtoint (ptr @sub_five to i64)], align 16

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(read, inaccessiblemem: none) uwtable
define dso_local i32 @tagged_data(i32 noundef %value, i32 noundef %index) local_unnamed_addr #0 {
entry:
  %data = alloca [4 x i32], align 16
  store i32 %value, ptr %data, align 16, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %data, i64 4
  %add = add i32 %value, 7
  store i32 %add, ptr %arrayinit.element, align 4, !tbaa !5
  %arrayinit.element1 = getelementptr inbounds nuw i8, ptr %data, i64 8
  %xor = xor i32 %value, -1515870811
  store i32 %xor, ptr %arrayinit.element1, align 8, !tbaa !5
  %arrayinit.element2 = getelementptr inbounds nuw i8, ptr %data, i64 12
  %not = xor i32 %value, -1
  store i32 %not, ptr %arrayinit.element2, align 4, !tbaa !5
  %and = and i32 %index, 3
  %idxprom = zext nneg i32 %and to i64
  %arrayidx = getelementptr inbounds nuw i32, ptr %data, i64 %idxprom
  %0 = ptrtoint ptr %arrayidx to i64
  %or = or disjoint i64 %0, 3
  %call = call fastcc ptr @untag(i64 noundef %or)
  %1 = load i32, ptr %call, align 4, !tbaa !5
  ret i32 %1
}

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) uwtable
define internal fastcc noundef ptr @untag(i64 noundef range(i64 3, 0) %bits) unnamed_addr #1 {
entry:
  %and = and i64 %bits, -4
  %0 = inttoptr i64 %and to ptr
  ret ptr %0
}

; Function Attrs: nounwind uwtable
define dso_local i32 @tagged_callback(i32 noundef %value, i32 noundef %which) local_unnamed_addr #2 {
entry:
  %and = and i32 %which, 1
  %idxprom = zext nneg i32 %and to i64
  %arrayidx = getelementptr inbounds nuw i64, ptr @callback_bits, i64 %idxprom
  %0 = load i64, ptr %arrayidx, align 8, !tbaa !9
  %or = or i64 %0, 3
  %call = tail call fastcc ptr @untag_callback(i64 noundef %or)
  %call1 = tail call i32 %call(i32 noundef %value) #5
  ret i32 %call1
}

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) uwtable
define internal fastcc noundef ptr @untag_callback(i64 noundef range(i64 3, 0) %bits) unnamed_addr #1 {
entry:
  %and = and i64 %bits, -4
  %0 = inttoptr i64 %and to ptr
  ret ptr %0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(read, inaccessiblemem: none) uwtable
define dso_local i32 @byte_roundtrip(i32 noundef %value) local_unnamed_addr #0 {
entry:
  %value.addr = alloca i32, align 4
  %p = alloca ptr, align 8
  store i32 %value, ptr %value.addr, align 4, !tbaa !5
  store ptr %value.addr, ptr %p, align 8, !tbaa !11
  %call = call fastcc i64 @fold_bytes(ptr noundef %p)
  %0 = inttoptr i64 %call to ptr
  %1 = load i32, ptr %0, align 4, !tbaa !5
  ret i32 %1
}

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read) uwtable
define internal fastcc i64 @fold_bytes(ptr noundef nonnull readonly captures(none) %b) unnamed_addr #3 {
entry:
  %0 = load i8, ptr %b, align 1, !tbaa !14
  %conv = zext i8 %0 to i64
  %arrayidx1 = getelementptr inbounds nuw i8, ptr %b, i64 1
  %1 = load i8, ptr %arrayidx1, align 1, !tbaa !14
  %conv2 = zext i8 %1 to i64
  %shl = shl nuw nsw i64 %conv2, 8
  %or = or disjoint i64 %shl, %conv
  %arrayidx3 = getelementptr inbounds nuw i8, ptr %b, i64 2
  %2 = load i8, ptr %arrayidx3, align 1, !tbaa !14
  %conv4 = zext i8 %2 to i64
  %shl5 = shl nuw nsw i64 %conv4, 16
  %or6 = or disjoint i64 %or, %shl5
  %arrayidx7 = getelementptr inbounds nuw i8, ptr %b, i64 3
  %3 = load i8, ptr %arrayidx7, align 1, !tbaa !14
  %conv8 = zext i8 %3 to i64
  %shl9 = shl nuw nsw i64 %conv8, 24
  %or10 = or disjoint i64 %or6, %shl9
  %arrayidx11 = getelementptr inbounds nuw i8, ptr %b, i64 4
  %4 = load i8, ptr %arrayidx11, align 1, !tbaa !14
  %conv12 = zext i8 %4 to i64
  %shl13 = shl nuw nsw i64 %conv12, 32
  %or14 = or disjoint i64 %or10, %shl13
  %arrayidx15 = getelementptr inbounds nuw i8, ptr %b, i64 5
  %5 = load i8, ptr %arrayidx15, align 1, !tbaa !14
  %conv16 = zext i8 %5 to i64
  %shl17 = shl nuw nsw i64 %conv16, 40
  %or18 = or i64 %or14, %shl17
  %arrayidx19 = getelementptr inbounds nuw i8, ptr %b, i64 6
  %6 = load i8, ptr %arrayidx19, align 1, !tbaa !14
  %conv20 = zext i8 %6 to i64
  %shl21 = shl nuw nsw i64 %conv20, 48
  %or22 = or i64 %or18, %shl21
  %arrayidx23 = getelementptr inbounds nuw i8, ptr %b, i64 7
  %7 = load i8, ptr %arrayidx23, align 1, !tbaa !14
  %conv24 = zext i8 %7 to i64
  %shl25 = shl nuw i64 %conv24, 56
  %or26 = or i64 %or22, %shl25
  ret i64 %or26
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef range(i32 0, 16) i32 @pointer_distance(i32 noundef %index) local_unnamed_addr #4 {
entry:
  %and = and i32 %index, 15
  ret i32 %and
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local range(i32 0, 16) i32 @alignment_offset(i32 noundef %index) local_unnamed_addr #4 {
entry:
  %data = alloca [16 x i8], align 16
  %and = and i32 %index, 15
  %idxprom = zext nneg i32 %and to i64
  %arrayidx = getelementptr inbounds nuw i8, ptr %data, i64 %idxprom
  %0 = ptrtoint ptr %arrayidx to i64
  %1 = trunc i64 %0 to i32
  %conv = and i32 %1, 15
  ret i32 %conv
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i64 @numeric_bits(i64 noundef %bits) local_unnamed_addr #4 {
entry:
  %call = tail call fastcc ptr @from_bits(i64 noundef %bits)
  %0 = ptrtoint ptr %call to i64
  ret i64 %0
}

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) uwtable
define internal fastcc noundef ptr @from_bits(i64 noundef %bits) unnamed_addr #1 {
entry:
  %0 = inttoptr i64 %bits to ptr
  ret ptr %0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(read, inaccessiblemem: none) uwtable
define dso_local range(i32 0, 256) i32 @pointer_patch(i32 noundef %value) local_unnamed_addr #0 {
entry:
  %data = alloca [8 x i8], align 8
  store i64 0, ptr %data, align 8
  %conv = trunc i32 %value to i8
  %arrayidx = getelementptr inbounds nuw i8, ptr %data, i64 2
  store i8 %conv, ptr %arrayidx, align 2, !tbaa !14
  %arrayidx1 = getelementptr inbounds nuw i8, ptr %data, i64 3
  %0 = ptrtoint ptr %arrayidx1 to i64
  %sub = add i64 %0, 255
  %p.0.insert.ext = and i64 %sub, 250
  %p.0.insert.mask = and i64 %0, -256
  %p.0.insert.insert = or disjoint i64 %p.0.insert.ext, %p.0.insert.mask
  %1 = inttoptr i64 %p.0.insert.insert to ptr
  %2 = load i8, ptr %1, align 2, !tbaa !14
  %conv5 = zext i8 %2 to i32
  ret i32 %conv5
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define internal noundef i32 @add_three(i32 noundef %x) #4 align 4 {
entry:
  %add = add i32 %x, 3
  ret i32 %add
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define internal noundef i32 @sub_five(i32 noundef %x) #4 align 4 {
entry:
  %sub = add i32 %x, -5
  ret i32 %sub
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(read, inaccessiblemem: none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #3 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #4 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #5 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!6, !6, i64 0}
!6 = !{!"int", !7, i64 0}
!7 = !{!"omnipotent char", !8, i64 0}
!8 = !{!"Simple C/C++ TBAA"}
!9 = !{!10, !10, i64 0}
!10 = !{!"long", !7, i64 0}
!11 = !{!12, !12, i64 0}
!12 = !{!"p1 int", !13, i64 0}
!13 = !{!"any pointer", !7, i64 0}
!14 = !{!7, !7, i64 0}
