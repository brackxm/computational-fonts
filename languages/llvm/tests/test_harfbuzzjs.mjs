// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent HarfBuzzJS execution through the unmodified shared register ABI.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import * as hb from '../../shared/vendor/harfbuzzjs/index.mjs';
import {RegisterFont} from '../../shared/playground/runtime.mjs';

const assets = new URL('../fonts/', import.meta.url);
const octets = values => values.flatMap(n => Array.from({length:8}, (_,i) => String((n >> BigInt(i*8)) & 255n)));
const cases = {
  max: [[['-5','-2'],'4294967294'], [['2147483648','2147483647'],'2147483647']],
  clang_max: [[['-9','7'],'7']],
  clang_mix: [[['10','20'],'93']],
  clang_indexed: [[['2','100'],'111'], [['3','100'],'103']],
  clang_loop: [[['5'],'10']],
  loop: [[['0'],'0'], [['6'],'15']],
  memory: [[['3','4276993775'],'4276993775']],
  rust_max: [[['-7','4'],'4']],
  rust_mix: [[['2','3'],'643']],
  clang_lookup: [[['2'],'7'],[['4294967295'],'11']],
  clang_copied: [[['2','100'],'110']],
  clang_checked_add: [[['4294967295','1'],'4294967296'],[['12','30'],'42']],
  clang_checked_mul: [[['2147483647','2'],'8589934590']],
  rust_lookup: [[['2'],'7'],[['4294967295'],'11']],
  rust_checked_add: [[['4294967295','1'],'4294967296'],[['12','30'],'42']],
  rust_checked_mul: [[['2147483647','2'],'8589934590']],
  clang_sat_add: [[['4294967295','1'],'4294967295']],
  clang_sat_sub: [[['-2147483648','1'],'2147483648']],
  clang_global_calls: [[['1','100'],'108'],[['1','100'],'108']],
  clang_pointer_table: [[['1','100'],'111'],[['0','0'],'11']],
  clang_pointer_copy: [[['1','100'],'101'],[['0','100'],'100']],
  rust_sat_add: [[['4294967295','1'],'4294967295']],
  rust_sat_sub: [[['-2147483648','1'],'2147483648']],
  rust_global_calls: [[['1','100'],'108'],[['1','100'],'108']],
  rust_pointer_table: [[['1','100'],'111'],[['0','0'],'11']],
  rust_pointer_copy: [[['1','100'],'101'],[['0','100'],'100']],
  clang_dispatch: [[['2','10','3'],'31'],[['1','10','3'],'29']],
  clang_dispatch_twice: [[['3','10','3'],'14'],[['3','10','3'],'14']],
  clang_copied_dispatch: [[['1','10','3'],'29']],
  clang_ctor_callback: [[['10','3'],'31']],
  clang_constructors: [[['5'],'27'],[['0'],'22']],
  rust_dispatch: [[['2','10','3'],'31'],[['1','10','3'],'29']],
  rust_dispatch_twice: [[['3','10','3'],'14'],[['3','10','3'],'14']],
  rust_copied_dispatch: [[['1','10','3'],'29']],
  rust_ctor_callback: [[['10','3'],'31']],
  alias_table: [[['1','50'],'37'],[['0','50'],'63']],
  rust_aliases: [[['1','4294967295'],'6'],[['0','35'],'42']],
  rust_merged_aliases: [[['0','35'],'42'],[['1','4294967295'],'6']],
  rust_alias_entry: [[['35'],'42'],[['4294967295'],'6']],
  clang_triple: [[['10','3'],['13','9','7']],[['0','1'],['1','1','18446744073709551615']]],
  clang_triple_callback: [[['1','10','3'],['13','9','18446744073709551609']],[['0','10','3'],['13','9','7']]],
  clang_triple_calls: [[['10','3'],'26']],
  clang_byval: [[['13','9','7'],'26'],[['0','0','0'],'7']],
  clang_byval_calls: [[['10','3'],'26']],
  rust_triple: [[['10','3'],octets([13n,9n,7n])],[['0','1'],octets([1n,1n,(1n<<64n)-1n])]],
  rust_triple_calls: [[['10','3'],'26']],
  rust_triple_callback: [[['1','10','3'],octets([13n,9n,(1n<<64n)-7n])],[['0','10','3'],octets([13n,9n,7n])]],
  clang_swap64: [[['81985529216486895'],'17279655951921914625'],[['1'],'72057594037927936']],
  clang_hinted_bits: [[['19088743'],'1732584193'],[['19088742'],'1721943168']],
  clang_assumed_bits: [[['19088743'],'2179458945'],[['1'],'2164260864']],
  rust_reverse32: [[['19088743'],'3869426816'],[['1'],'2147483648']],
  rust_hinted_bits: [[['19088743'],'1732584193'],[['19088742'],'1721943168']],
  rust_assumed_bits: [[['19088743'],'2179458945'],[['1'],'2164260864']],
  clang_bool_contract: [[['1','100'],'111'],[['0','100'],'107']],
  clang_aligned_contract: [[['2','100'],'111'],[['3','100'],'117']],
  clang_offset_contract: [[['3','100'],'111'],[['0','100'],'103']],
  rust_bool_contract: [[['0','100'],'107'],[['1','100'],'111']],
  rust_reference_contract: [[['1','100'],'129'],[['0','100'],'113']],
  range_guard: [[['0'],'0'],[['255'],'255'],[['254'],'254'],[['1'],'1']],
  dynamic_stack: [[['1','7'],'7'],[['8','100'],'100'],[['16','255'],'255']],
  clang_vla: [[['3','100'],'107'],[['0','100'],'101']],
  clang_vla_scoped: [[['3','100'],'110'],[['0','100'],'107']],
  clang_dynamic_objectsize: [[['3','2'],'5'],[['0','3'],'1']],
  clang_checked_copy: [[['8','100'],'103'],[['0','100'],'100']],
  clang_checked_move: [[['7','100'],'1893'],[['0','100'],'2150']],
  clang_checked_set: [[['8','42'],'10794'],[['1','255'],'255'],[['0','255'],'0']],
  clang_bit33: [[['8589934591','1','32'],'1'],[['4294967296','0','0'],'0']],
  clang_optimized_sum: [[['4294967295'],'2147483649'],[['5'],'10'],[['0'],'0']],
  clang_wide_add: [[['18446744073709551615','0','1','0'],['0','1']],
    [['18446744073709551615','18446744073709551615','1','0'],['0','0']]],
  rust_wide_rotate: [[['1','0','65'],['0','2']],[['0','1','64'],['1','0']]],
  rust_wide_saturate: [[['18446744073709551615','18446744073709551615','1','0'],['18446744073709551615','18446744073709551615']],
    [['18446744073709551615','0','1','0'],['0','1']]],
};
for (const [name, inputs] of Object.entries(cases)) {
  test(name + ': LLVM font computes with browser HarfBuzz', async () => {
    const bytes = await readFile(new URL(name+'.ttf',assets));
    const manifest = JSON.parse(await readFile(new URL(name+'.json',assets)));
    const font = await RegisterFont.create(hb,bytes,manifest);
    for (const [args,expected] of inputs) {
      const results = font.invoke(args).results;
      if (Array.isArray(expected)) assert.deepEqual(results.map(value => value.unsigned),expected);
      else assert.equal(results[0].unsigned,expected);
    }
    assert.throws(() => font.invoke(inputs[0][0],false), {name:'IncompleteShaping'});
    if (name==='loop') {
      assert.throws(() => font.invoke(['15']), {name:'ExecutionBoundExceeded',message:'block_steps'});
    }
    if (name.endsWith('_assumed_bits')) {
      assert.throws(() => font.invoke(['0']), {name:'WasmTrap',message:'undefined_behavior'});
    }
    if (name==='range_guard') {
      assert.throws(() => font.invoke(['42']), {name:'WasmTrap',message:'poison_result'});
    }
    if (name==='dynamic_stack') {
      assert.throws(() => font.invoke(['17','7']), {name:'ExecutionBoundExceeded',message:'dynamic_alloca_bytes'});
      assert.throws(() => font.invoke(['0','7']), {name:'WasmTrap',message:'invalid_memory'});
    }
    if (['clang_checked_copy','clang_checked_move','clang_checked_set'].includes(name)) {
      assert.throws(() => font.invoke([name==='clang_checked_move'?'8':'9','42']),
        {name:'WasmTrap',message:'buffer_overflow'});
    }
  });
}
