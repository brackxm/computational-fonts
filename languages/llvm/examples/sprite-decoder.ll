; ModuleID = 'sprite-decoder.c'
source_filename = "sprite-decoder.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%struct.Sprite = type { i32, [16 x i32] }

@palette = internal unnamed_addr constant [8 x i32] [i32 0, i32 -8370347, i32 -8362532, i32 -10306561, i32 -4197633, i32 -8822227, i32 -4470681, i32 -6985644], align 16

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: write) uwtable
define dso_local void @sprite_decode(ptr dead_on_unwind noalias writable writeonly sret(%struct.Sprite) align 4 captures(none) initializes((0, 68)) %0, <16 x i8> noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = extractelement <16 x i8> %1, i64 15
  %5 = extractelement <16 x i8> %1, i64 14
  %6 = extractelement <16 x i8> %1, i64 13
  %7 = extractelement <16 x i8> %1, i64 12
  %8 = extractelement <16 x i8> %1, i64 11
  %9 = extractelement <16 x i8> %1, i64 10
  %10 = extractelement <16 x i8> %1, i64 9
  %11 = extractelement <16 x i8> %1, i64 8
  %12 = extractelement <16 x i8> %1, i64 7
  %13 = extractelement <16 x i8> %1, i64 6
  %14 = extractelement <16 x i8> %1, i64 5
  %15 = extractelement <16 x i8> %1, i64 4
  %16 = extractelement <16 x i8> %1, i64 3
  %17 = extractelement <16 x i8> %1, i64 2
  %18 = extractelement <16 x i8> %1, i64 1
  %19 = extractelement <16 x i8> %1, i64 0
  %20 = insertelement <16 x i32> <i32 0, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison, i32 poison>, i32 %2, i64 1
  %21 = shufflevector <16 x i32> %20, <16 x i32> poison, <16 x i32> <i32 0, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1, i32 1>
  %22 = insertelement <16 x i32> <i32 poison, i32 1, i32 2, i32 3, i32 4, i32 5, i32 6, i32 7, i32 8, i32 9, i32 10, i32 11, i32 12, i32 13, i32 14, i32 15>, i32 %2, i64 0
  %23 = icmp ne <16 x i32> %21, %22
  %24 = icmp ugt <16 x i32> %21, %22
  %25 = shufflevector <16 x i1> %23, <16 x i1> %24, <16 x i32> <i32 0, i32 17, i32 18, i32 19, i32 20, i32 21, i32 22, i32 23, i32 24, i32 25, i32 26, i32 27, i32 28, i32 29, i32 30, i32 31>
  %26 = and i8 %19, 7
  %27 = insertelement <16 x i8> poison, i8 %26, i64 0
  %28 = shufflevector <16 x i8> %27, <16 x i8> poison, <16 x i32> zeroinitializer
  %29 = and i8 %18, 7
  %30 = insertelement <16 x i8> poison, i8 %29, i64 0
  %31 = shufflevector <16 x i8> %30, <16 x i8> poison, <16 x i32> zeroinitializer
  %32 = and i8 %17, 7
  %33 = insertelement <16 x i8> poison, i8 %32, i64 0
  %34 = shufflevector <16 x i8> %33, <16 x i8> poison, <16 x i32> zeroinitializer
  %35 = and i8 %16, 7
  %36 = insertelement <16 x i8> poison, i8 %35, i64 0
  %37 = shufflevector <16 x i8> %36, <16 x i8> poison, <16 x i32> zeroinitializer
  %38 = and i8 %15, 7
  %39 = insertelement <16 x i8> poison, i8 %38, i64 0
  %40 = shufflevector <16 x i8> %39, <16 x i8> poison, <16 x i32> zeroinitializer
  %41 = and i8 %14, 7
  %42 = insertelement <16 x i8> poison, i8 %41, i64 0
  %43 = shufflevector <16 x i8> %42, <16 x i8> poison, <16 x i32> zeroinitializer
  %44 = and i8 %13, 7
  %45 = insertelement <16 x i8> poison, i8 %44, i64 0
  %46 = shufflevector <16 x i8> %45, <16 x i8> poison, <16 x i32> zeroinitializer
  %47 = and i8 %12, 7
  %48 = insertelement <16 x i8> poison, i8 %47, i64 0
  %49 = shufflevector <16 x i8> %48, <16 x i8> poison, <16 x i32> zeroinitializer
  %50 = and i8 %11, 7
  %51 = insertelement <16 x i8> poison, i8 %50, i64 0
  %52 = shufflevector <16 x i8> %51, <16 x i8> poison, <16 x i32> zeroinitializer
  %53 = and i8 %10, 7
  %54 = insertelement <16 x i8> poison, i8 %53, i64 0
  %55 = shufflevector <16 x i8> %54, <16 x i8> poison, <16 x i32> zeroinitializer
  %56 = and i8 %9, 7
  %57 = insertelement <16 x i8> poison, i8 %56, i64 0
  %58 = shufflevector <16 x i8> %57, <16 x i8> poison, <16 x i32> zeroinitializer
  %59 = and i8 %8, 7
  %60 = insertelement <16 x i8> poison, i8 %59, i64 0
  %61 = shufflevector <16 x i8> %60, <16 x i8> poison, <16 x i32> zeroinitializer
  %62 = and i8 %7, 7
  %63 = insertelement <16 x i8> poison, i8 %62, i64 0
  %64 = shufflevector <16 x i8> %63, <16 x i8> poison, <16 x i32> zeroinitializer
  %65 = and i8 %6, 7
  %66 = insertelement <16 x i8> poison, i8 %65, i64 0
  %67 = shufflevector <16 x i8> %66, <16 x i8> poison, <16 x i32> zeroinitializer
  %68 = and i8 %5, 7
  %69 = insertelement <16 x i8> poison, i8 %68, i64 0
  %70 = shufflevector <16 x i8> %69, <16 x i8> poison, <16 x i32> zeroinitializer
  %71 = lshr <16 x i8> %1, splat (i8 4)
  %72 = select <16 x i1> %25, <16 x i8> %71, <16 x i8> zeroinitializer
  %73 = shufflevector <16 x i8> %72, <16 x i8> poison, <2 x i32> <i32 0, i32 poison>
  %74 = shufflevector <16 x i8> %72, <16 x i8> poison, <16 x i32> zeroinitializer
  %75 = icmp samesign ult <16 x i8> %74, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %76 = select <16 x i1> %75, <16 x i8> %31, <16 x i8> %28
  %77 = shufflevector <16 x i8> %72, <16 x i8> poison, <2 x i32> <i32 1, i32 poison>
  %78 = add nuw nsw <2 x i8> %73, %77
  %79 = extractelement <2 x i8> %78, i64 0
  %80 = shufflevector <2 x i8> %78, <2 x i8> poison, <16 x i32> zeroinitializer
  %81 = icmp samesign ult <16 x i8> %80, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %82 = select <16 x i1> %81, <16 x i8> %34, <16 x i8> %76
  %83 = extractelement <16 x i8> %72, i64 2
  %84 = add nuw nsw i8 %79, %83
  %85 = insertelement <16 x i8> poison, i8 %84, i64 0
  %86 = shufflevector <16 x i8> %85, <16 x i8> poison, <16 x i32> zeroinitializer
  %87 = icmp ult <16 x i8> %86, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %88 = select <16 x i1> %87, <16 x i8> %37, <16 x i8> %82
  %89 = extractelement <16 x i8> %72, i64 3
  %90 = add nuw nsw i8 %84, %89
  %91 = insertelement <16 x i8> poison, i8 %90, i64 0
  %92 = shufflevector <16 x i8> %91, <16 x i8> poison, <16 x i32> zeroinitializer
  %93 = icmp ult <16 x i8> %92, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %94 = select <16 x i1> %93, <16 x i8> %40, <16 x i8> %88
  %95 = extractelement <16 x i8> %72, i64 4
  %96 = add nuw nsw i8 %90, %95
  %97 = insertelement <16 x i8> poison, i8 %96, i64 0
  %98 = shufflevector <16 x i8> %97, <16 x i8> poison, <16 x i32> zeroinitializer
  %99 = icmp ult <16 x i8> %98, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %100 = select <16 x i1> %99, <16 x i8> %43, <16 x i8> %94
  %101 = extractelement <16 x i8> %72, i64 5
  %102 = add nuw nsw i8 %96, %101
  %103 = insertelement <16 x i8> poison, i8 %102, i64 0
  %104 = shufflevector <16 x i8> %103, <16 x i8> poison, <16 x i32> zeroinitializer
  %105 = icmp ult <16 x i8> %104, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %106 = select <16 x i1> %105, <16 x i8> %46, <16 x i8> %100
  %107 = extractelement <16 x i8> %72, i64 6
  %108 = add nuw nsw i8 %102, %107
  %109 = insertelement <16 x i8> poison, i8 %108, i64 0
  %110 = shufflevector <16 x i8> %109, <16 x i8> poison, <16 x i32> zeroinitializer
  %111 = icmp ult <16 x i8> %110, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %112 = select <16 x i1> %111, <16 x i8> %49, <16 x i8> %106
  %113 = extractelement <16 x i8> %72, i64 7
  %114 = add nuw nsw i8 %108, %113
  %115 = insertelement <16 x i8> poison, i8 %114, i64 0
  %116 = shufflevector <16 x i8> %115, <16 x i8> poison, <16 x i32> zeroinitializer
  %117 = icmp ult <16 x i8> %116, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %118 = select <16 x i1> %117, <16 x i8> %52, <16 x i8> %112
  %119 = extractelement <16 x i8> %72, i64 8
  %120 = add nuw i8 %114, %119
  %121 = insertelement <16 x i8> poison, i8 %120, i64 0
  %122 = shufflevector <16 x i8> %121, <16 x i8> poison, <16 x i32> zeroinitializer
  %123 = icmp ult <16 x i8> %122, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %124 = select <16 x i1> %123, <16 x i8> %55, <16 x i8> %118
  %125 = extractelement <16 x i8> %72, i64 9
  %126 = add nuw i8 %120, %125
  %127 = insertelement <16 x i8> poison, i8 %126, i64 0
  %128 = shufflevector <16 x i8> %127, <16 x i8> poison, <16 x i32> zeroinitializer
  %129 = icmp ult <16 x i8> %128, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %130 = select <16 x i1> %129, <16 x i8> %58, <16 x i8> %124
  %131 = extractelement <16 x i8> %72, i64 10
  %132 = add nuw i8 %126, %131
  %133 = insertelement <16 x i8> poison, i8 %132, i64 0
  %134 = shufflevector <16 x i8> %133, <16 x i8> poison, <16 x i32> zeroinitializer
  %135 = icmp ult <16 x i8> %134, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %136 = select <16 x i1> %135, <16 x i8> %61, <16 x i8> %130
  %137 = extractelement <16 x i8> %72, i64 11
  %138 = add nuw i8 %132, %137
  %139 = insertelement <16 x i8> poison, i8 %138, i64 0
  %140 = shufflevector <16 x i8> %139, <16 x i8> poison, <16 x i32> zeroinitializer
  %141 = icmp ult <16 x i8> %140, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %142 = select <16 x i1> %141, <16 x i8> %64, <16 x i8> %136
  %143 = extractelement <16 x i8> %72, i64 12
  %144 = add nuw i8 %138, %143
  %145 = insertelement <16 x i8> poison, i8 %144, i64 0
  %146 = shufflevector <16 x i8> %145, <16 x i8> poison, <16 x i32> zeroinitializer
  %147 = icmp ult <16 x i8> %146, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %148 = select <16 x i1> %147, <16 x i8> %67, <16 x i8> %142
  %149 = extractelement <16 x i8> %72, i64 13
  %150 = add nuw i8 %144, %149
  %151 = insertelement <16 x i8> poison, i8 %150, i64 0
  %152 = shufflevector <16 x i8> %151, <16 x i8> poison, <16 x i32> zeroinitializer
  %153 = icmp ult <16 x i8> %152, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %154 = select <16 x i1> %153, <16 x i8> %70, <16 x i8> %148
  %155 = extractelement <16 x i8> %72, i64 14
  %156 = add nuw i8 %150, %155
  %157 = insertelement <16 x i8> poison, i8 %156, i64 0
  %158 = shufflevector <16 x i8> %157, <16 x i8> poison, <16 x i32> zeroinitializer
  %159 = icmp ult <16 x i8> %158, <i8 1, i8 2, i8 3, i8 4, i8 5, i8 6, i8 7, i8 8, i8 9, i8 10, i8 11, i8 12, i8 13, i8 14, i8 15, i8 16>
  %160 = and i8 %4, 7
  %161 = insertelement <16 x i8> poison, i8 %160, i64 0
  %162 = shufflevector <16 x i8> %161, <16 x i8> poison, <16 x i32> zeroinitializer
  %163 = select <16 x i1> %159, <16 x i8> %162, <16 x i8> %154
  %164 = extractelement <16 x i8> %72, i64 15
  %165 = add nuw i8 %156, %164
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 4 dereferenceable(68) %0, i8 0, i64 68, i1 false)
  %166 = icmp ugt i32 %2, 16
  br i1 %166, label %183, label %167

167:                                              ; preds = %3
  %168 = and <16 x i8> %1, splat (i8 8)
  %169 = icmp ne <16 x i8> %168, zeroinitializer
  %170 = and <16 x i1> %25, %169
  %171 = bitcast <16 x i1> %170 to i16
  %172 = icmp ne i16 %171, 0
  %173 = icmp eq <16 x i8> %72, zeroinitializer
  %174 = and <16 x i1> %25, %173
  %175 = bitcast <16 x i1> %174 to i16
  %176 = icmp ne i16 %175, 0
  %177 = select i1 %176, i1 true, i1 %172
  %178 = select i1 %176, i32 2, i32 3
  br i1 %177, label %183, label %179

179:                                              ; preds = %167
  %180 = icmp ult i8 %165, 16
  br i1 %180, label %183, label %181

181:                                              ; preds = %179
  %182 = icmp eq i8 %165, 16
  br i1 %182, label %185, label %183

183:                                              ; preds = %167, %3, %181, %179
  %184 = phi i32 [ 4, %179 ], [ 5, %181 ], [ %178, %167 ], [ 1, %3 ]
  store i32 %184, ptr %0, align 4, !tbaa !5
  br label %266

185:                                              ; preds = %181
  %186 = getelementptr inbounds nuw i8, ptr %0, i64 4
  %187 = extractelement <16 x i8> %163, i64 0
  %188 = zext i8 %187 to i64
  %189 = getelementptr inbounds nuw i32, ptr @palette, i64 %188
  %190 = load i32, ptr %189, align 4, !tbaa !10
  store i32 %190, ptr %186, align 4, !tbaa !10
  %191 = extractelement <16 x i8> %163, i64 1
  %192 = zext i8 %191 to i64
  %193 = getelementptr inbounds nuw i32, ptr @palette, i64 %192
  %194 = load i32, ptr %193, align 4, !tbaa !10
  %195 = getelementptr inbounds nuw i8, ptr %0, i64 8
  store i32 %194, ptr %195, align 4, !tbaa !10
  %196 = extractelement <16 x i8> %163, i64 2
  %197 = zext i8 %196 to i64
  %198 = getelementptr inbounds nuw i32, ptr @palette, i64 %197
  %199 = load i32, ptr %198, align 4, !tbaa !10
  %200 = getelementptr inbounds nuw i8, ptr %0, i64 12
  store i32 %199, ptr %200, align 4, !tbaa !10
  %201 = extractelement <16 x i8> %163, i64 3
  %202 = zext i8 %201 to i64
  %203 = getelementptr inbounds nuw i32, ptr @palette, i64 %202
  %204 = load i32, ptr %203, align 4, !tbaa !10
  %205 = getelementptr inbounds nuw i8, ptr %0, i64 16
  store i32 %204, ptr %205, align 4, !tbaa !10
  %206 = extractelement <16 x i8> %163, i64 4
  %207 = zext i8 %206 to i64
  %208 = getelementptr inbounds nuw i32, ptr @palette, i64 %207
  %209 = load i32, ptr %208, align 4, !tbaa !10
  %210 = getelementptr inbounds nuw i8, ptr %0, i64 20
  store i32 %209, ptr %210, align 4, !tbaa !10
  %211 = extractelement <16 x i8> %163, i64 5
  %212 = zext i8 %211 to i64
  %213 = getelementptr inbounds nuw i32, ptr @palette, i64 %212
  %214 = load i32, ptr %213, align 4, !tbaa !10
  %215 = getelementptr inbounds nuw i8, ptr %0, i64 24
  store i32 %214, ptr %215, align 4, !tbaa !10
  %216 = extractelement <16 x i8> %163, i64 6
  %217 = zext i8 %216 to i64
  %218 = getelementptr inbounds nuw i32, ptr @palette, i64 %217
  %219 = load i32, ptr %218, align 4, !tbaa !10
  %220 = getelementptr inbounds nuw i8, ptr %0, i64 28
  store i32 %219, ptr %220, align 4, !tbaa !10
  %221 = extractelement <16 x i8> %163, i64 7
  %222 = zext i8 %221 to i64
  %223 = getelementptr inbounds nuw i32, ptr @palette, i64 %222
  %224 = load i32, ptr %223, align 4, !tbaa !10
  %225 = getelementptr inbounds nuw i8, ptr %0, i64 32
  store i32 %224, ptr %225, align 4, !tbaa !10
  %226 = getelementptr inbounds nuw i8, ptr %0, i64 36
  %227 = getelementptr inbounds nuw i8, ptr %0, i64 40
  %228 = getelementptr inbounds nuw i8, ptr %0, i64 44
  %229 = getelementptr inbounds nuw i8, ptr %0, i64 48
  %230 = getelementptr inbounds nuw i8, ptr %0, i64 52
  %231 = getelementptr inbounds nuw i8, ptr %0, i64 56
  %232 = getelementptr inbounds nuw i8, ptr %0, i64 60
  %233 = extractelement <16 x i8> %163, i64 8
  %234 = zext i8 %233 to i64
  %235 = getelementptr inbounds nuw i32, ptr @palette, i64 %234
  %236 = load i32, ptr %235, align 4, !tbaa !10
  store i32 %236, ptr %226, align 4, !tbaa !10
  %237 = extractelement <16 x i8> %163, i64 9
  %238 = zext i8 %237 to i64
  %239 = getelementptr inbounds nuw i32, ptr @palette, i64 %238
  %240 = load i32, ptr %239, align 4, !tbaa !10
  store i32 %240, ptr %227, align 4, !tbaa !10
  %241 = extractelement <16 x i8> %163, i64 10
  %242 = zext i8 %241 to i64
  %243 = getelementptr inbounds nuw i32, ptr @palette, i64 %242
  %244 = load i32, ptr %243, align 4, !tbaa !10
  store i32 %244, ptr %228, align 4, !tbaa !10
  %245 = extractelement <16 x i8> %163, i64 11
  %246 = zext i8 %245 to i64
  %247 = getelementptr inbounds nuw i32, ptr @palette, i64 %246
  %248 = load i32, ptr %247, align 4, !tbaa !10
  store i32 %248, ptr %229, align 4, !tbaa !10
  %249 = extractelement <16 x i8> %163, i64 12
  %250 = zext i8 %249 to i64
  %251 = getelementptr inbounds nuw i32, ptr @palette, i64 %250
  %252 = load i32, ptr %251, align 4, !tbaa !10
  store i32 %252, ptr %230, align 4, !tbaa !10
  %253 = extractelement <16 x i8> %163, i64 13
  %254 = zext i8 %253 to i64
  %255 = getelementptr inbounds nuw i32, ptr @palette, i64 %254
  %256 = load i32, ptr %255, align 4, !tbaa !10
  store i32 %256, ptr %231, align 4, !tbaa !10
  %257 = extractelement <16 x i8> %163, i64 14
  %258 = zext i8 %257 to i64
  %259 = getelementptr inbounds nuw i32, ptr @palette, i64 %258
  %260 = load i32, ptr %259, align 4, !tbaa !10
  store i32 %260, ptr %232, align 4, !tbaa !10
  %261 = extractelement <16 x i8> %163, i64 15
  %262 = zext i8 %261 to i64
  %263 = getelementptr inbounds nuw i32, ptr @palette, i64 %262
  %264 = load i32, ptr %263, align 4, !tbaa !10
  %265 = getelementptr inbounds nuw i8, ptr %0, i64 64
  store i32 %264, ptr %265, align 4, !tbaa !10
  br label %266

266:                                              ; preds = %185, %183
  ret void
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr writeonly captures(none), i8, i64, i1 immarg) #1

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: write) uwtable "min-legal-vector-width"="128" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: write) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!6, !7, i64 0}
!6 = !{!"", !7, i64 0, !8, i64 4}
!7 = !{!"int", !8, i64 0}
!8 = !{!"omnipotent char", !9, i64 0}
!9 = !{!"Simple C/C++ TBAA"}
!10 = !{!7, !7, i64 0}
