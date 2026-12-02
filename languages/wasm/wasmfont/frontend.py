"""Self-contained integer WAT reader, binary writer and V8-validated module loader.

The native compiler uses this frontend; old prototype parsers remain available
for backwards compatibility. No package download is required. Unsupported Wasm
proposals and imports are rejected explicitly.
"""
from __future__ import annotations
from dataclasses import dataclass
import re
import tempfile
from pathlib import Path
from .ir import Function, BlockType, IndirectCall, TableUse, table_operand, block_signature, OPS, MEMOPS
from .opcodes import EXTRA, BULK_MEMORY, BULK_TABLE
from .conversions import CONVERSIONS
from .module import Module, ElementSegment, load_binary
from .validation import validate
from .initializers import ConstantExpression
from .types import ReferenceType,is_reference,signature_keys,signature_key

TYPES = {'i32':0x7f, 'i64':0x7e, 'funcref':0x70}
OPCODES = {name:opcode for opcode,name in {**OPS,**EXTRA,**CONVERSIONS,**MEMOPS}.items()}
OPCODES.update({'local.get':0x20,'local.set':0x21,'local.tee':0x22,
                'global.get':0x23,'global.set':0x24,'i32.const':0x41,
                'i64.const':0x42,'memory.size':0x3f,'memory.grow':0x40,
                'return':0x0f,'else':0x05,'end':0x0b})
OPCODES.update({name:0xfc for name in {**BULK_MEMORY,**BULK_TABLE}})


@dataclass(frozen=True)
class TextString:
    """Quoted bytes, distinct from unquoted keywords, identifiers and numbers."""
    data: bytes


def tokenize(text: str) -> list:
    out=[]; i=0
    while i<len(text):
        if text[i].isspace(): i+=1; continue
        if text.startswith(';;',i):
            while i<len(text) and text[i] not in '\r\n':i+=1
            continue
        if text.startswith('(;',i):
            i+=2; depth=1
            while depth:
                if i>=len(text): raise ValueError('unclosed WAT block comment')
                if text.startswith('(;',i): depth+=1; i+=2
                elif text.startswith(';)',i): depth-=1; i+=2
                else: i+=1
            continue
        if text[i] in '()': out.append(text[i]); i+=1; continue
        if text[i]=='"':
            i+=1; raw=bytearray()
            while i<len(text) and text[i]!='"':
                if text[i]!='\\': raw.extend(text[i].encode('utf-8')); i+=1; continue
                i+=1
                if i>=len(text): raise ValueError('truncated WAT string escape')
                if re.fullmatch('[0-9a-fA-F]{2}',text[i:i+2]):
                    raw.append(int(text[i:i+2],16)); i+=2
                elif text.startswith('u{',i):
                    end=text.find('}',i+2)
                    if end<0: raise ValueError('invalid Unicode escape')
                    raw.extend(chr(int(text[i+2:end].replace('_',''),16)).encode('utf-8')); i=end+1
                elif text[i] in 'nt\\\'"r':
                    raw.extend({'n':b'\n','t':b'\t','r':b'\r','\\':b'\\',"'":b"'",'"':b'"'}[text[i]]); i+=1
                else: raise ValueError('unsupported WAT string escape')
            if i>=len(text): raise ValueError('unclosed WAT string')
            # Names are decoded as UTF-8 later; data segments retain raw bytes.
            out.append(TextString(bytes(raw))); i+=1; continue
        j=i
        while i<len(text) and not text[i].isspace() and text[i] not in '()' and not text.startswith(';;',i): i+=1
        out.append(text[j:i])
    return out


def sexpr(text: str) -> list:
    tokens=tokenize(text); stack=[[]]
    for t in tokens:
        if type(t) is str and t=='(': stack.append([])
        elif type(t) is str and t==')':
            if len(stack)==1: raise ValueError('unmatched closing parenthesis')
            item=stack.pop(); stack[-1].append(item)
        else: stack[-1].append(t)
    if len(stack)!=1 or len(stack[0])!=1 or not isinstance(stack[0][0],list):
        raise ValueError('expected one balanced WAT module')
    return stack[0][0]


def integer(token):
    if type(token) is not str:raise ValueError('integer requires an unquoted token')
    s=token.replace('_','')
    return int(s,16 if s.lstrip('+-').startswith('0x') else 10)


def integer_literal(token,width):
    value=integer(token)
    if not -(1<<(width-1))<=value<(1<<width):
        raise ValueError('integer literal out of range')
    return value


def name_string(value):
    if not isinstance(value,TextString): raise ValueError('expected quoted name')
    return value.data.decode('utf-8')


def index(token, names):
    if type(token) is not str:raise ValueError('index requires an unquoted identifier or integer')
    if str(token).startswith('$'):
        if token not in names: raise ValueError(f'unknown identifier {token}')
        return names[token]
    value=integer(token)
    if not 0<=value<=0xffffffff:raise ValueError('index must be an unsigned 32-bit integer')
    return value


def heap_type(token,type_names):
    if token=='func':return 'func'
    return index(token,type_names)


def value_type(token,type_names):
    if isinstance(token,str) and token in TYPES:return token
    if isinstance(token,list) and token and token[0]=='ref':
        nullable=len(token)==3 and token[1]=='null'
        if len(token)!=(3 if nullable else 2):raise ValueError('invalid reference type')
        return ReferenceType(heap_type(token[-1],type_names),nullable)
    raise NotImplementedError('only i32/i64 and function-reference value types are supported')


def declaration(items, kind, destination, names,type_names=None):
    args=items[1:]
    if args and str(args[0]).startswith('$'):
        if len(args)!=2: raise ValueError('named declaration requires one type')
        if args[0] in names: raise ValueError('duplicate local identifier')
        names[args[0]]=len(destination)
        args=args[1:]
    if not args:
        raise NotImplementedError(f'only i32/i64/funcref {kind} declarations are supported')
    destination.extend(value_type(x,type_names or {}) for x in args)


def declarations(module):
    """All value types, including compact block types and typed segments."""
    yield from module.global_types
    for pair in module.function_types:
        for group in pair:yield from group
    for table in module.tables:yield table.element_type
    for element in module.elements:yield element.element_type
    for fn in module.functions:
        yield from fn.params+fn.results+fn.locals
        for op,arg in fn.code:
            if isinstance(arg,BlockType):yield from arg.params+arg.results
            elif isinstance(arg,ReferenceType) or op=='select_t':yield arg


def check_reference_indices(module):
    count=len(module.function_types)
    for typ in declarations(module):
        if isinstance(typ,ReferenceType) and isinstance(typ.heap,int) and not 0<=typ.heap<count:
            raise ValueError('heap type index out of range')
    code=[fn.code for fn in module.functions]+[expression.code for expression in module.constant_expressions.values()]
    if any(op=='ref.null' and arg is not None and not 0<=arg<count for body in code for op,arg in body):
        raise ValueError('heap type index out of range')


def parse_text(text: str) -> Module:
    root=sexpr(text)
    if not root or root[0]!='module': raise ValueError('expected module')
    fields=root[1:]
    if fields and isinstance(fields[0],str) and fields[0].startswith('$'): fields=fields[1:]
    if any(not isinstance(x,list) or not x for x in fields): raise ValueError('invalid module field')
    allowed={'func','type','memory','global','data','export','table','elem','start'}
    for x in fields:
        if x[0] not in allowed: raise NotImplementedError(f'unsupported module field: {x[0]}')
    function_fields=[x for x in fields if x[0]=='func']
    global_fields=[x for x in fields if x[0]=='global']
    def identifiers(entries):
        d={}
        for i,f in enumerate(entries):
            if len(f)>1 and isinstance(f[1],str) and f[1].startswith('$'):
                if f[1] in d: raise ValueError('duplicate identifier')
                d[f[1]]=i
        return d
    fnames=identifiers(function_fields); gnames=identifiers(global_fields)
    dnames=identifiers([x for x in fields if x[0]=='data'])
    table_fields=[x for x in fields if x[0]=='table'];table_names=identifiers(table_fields)
    enames=identifiers([x for x in fields if x[0]=='elem'])
    signatures=[]; tnames=identifiers([x for x in fields if x[0]=='type'])
    for x in fields:
        if x[0]!='type': continue
        parts=x[1:]
        if parts and isinstance(parts[0],str):
            parts.pop(0)
        if len(parts)!=1 or not isinstance(parts[0],list) or parts[0][0]!='func':
            raise NotImplementedError('only function types supported')
        params=[]; results=[]
        for group in parts[0][1:]:
            if group[0]=='param': declaration(group,'param',params,{},tnames)
            elif group[0]=='result': declaration(group,'result',results,{},tnames)
            else: raise NotImplementedError('unsupported type declaration')
        signatures.append((params,results))
    type_keys=signature_keys(signatures)
    module=Module([])
    module.function_types=signatures
    module.initial_pages=0; module.maximum_pages=0
    def initializer(items,typ,key):
        expression=ConstantExpression(tuple(InstructionText({},fnames,gnames,signatures,tnames).sequence(items)))
        value=expression.evaluate(typ,list(zip(module.global_types,module.mutable,module.globals)))
        module.constant_expressions[key]=expression
        return value
    def initializer_offset(expression,key):
        items=expression[1:] if expression and expression[0]=='offset' else [expression]
        try:return initializer(items,'i32',key)
        except ValueError as error:raise ValueError(f'{key[0]} offset: {error}') from error
    for table_field in table_fields:
        vals=table_field[1:]
        if vals and isinstance(vals[0],str) and vals[0].startswith('$'):vals=vals[1:]
        while vals and isinstance(vals[0],list) and vals[0] and vals[0][0]=='export':vals=vals[1:]
        type_at=next((i for i,value in enumerate(vals) if value=='funcref' or isinstance(value,list) and value and value[0]=='ref'),None)
        if type_at is None:raise NotImplementedError('only funcref and typed function-reference tables supported')
        typ=value_type(vals[type_at],tnames)
        limits=[integer(v) for v in vals[:type_at]]
        if not 1<=len(limits)<=2:raise ValueError('table requires minimum and optional maximum')
        minimum=limits[0];maximum=limits[1] if len(limits)==2 else None
        if not 0<=minimum<=256 or maximum is not None and not minimum<=maximum<=256:
            raise ValueError('table limits must be within 0..256')
        initial=None
        if vals[type_at+1:]:initial=initializer(vals[type_at+1:],typ,('table',len(module.tables)))
        elif isinstance(typ,ReferenceType) and not typ.nullable:raise ValueError('non-null table requires an initializer')
        module.add_table([initial]*minimum,maximum,typ)
    def export(n,kind,idx):
        n=name_string(n)
        if n in module.exports: raise ValueError('duplicate export')
        module.exports[n]=(kind,idx)
    def inline_export(items,kind,idx):
        if len(items)!=2:raise ValueError('inline export requires exactly one name')
        export(items[1],kind,idx)
    declaration_order={'export':0,'type':1,'param':2,'result':3,'local':4}
    for field in function_fields:
        items=field[1:]
        if items and isinstance(items[0],str) and items[0].startswith('$'): items=items[1:]
        params=[]; results=[]; local_types=[]; names={}; body=[]; typeuse=None
        phase=0
        for item in items:
            if phase<5 and isinstance(item,list) and item and item[0] in declaration_order:
                kind=item[0]
                if declaration_order[kind]<phase:raise ValueError('out-of-order function declaration: '+kind)
                phase=declaration_order[kind]
                if kind=='export':continue # Collected below in module-field order.
                if kind=='param': declaration(item,kind,params,names,tnames)
                elif kind=='result': declaration(item,kind,results,{},tnames)
                elif kind=='local':
                    alltypes=params+local_types
                    declaration(item,kind,alltypes,names,tnames); local_types=alltypes[len(params):]
                else:
                    if len(item)!=2:raise ValueError('type use requires exactly one index')
                    if typeuse is not None:raise ValueError('duplicate type use')
                    type_index=index(item[1],tnames)
                    if type_index>=len(signatures):raise ValueError('type index out of range')
                    typeuse=signatures[type_index]
            else: phase=5; body.append(item)
        if typeuse:
            if params or results:
                if signature_key(params,results,type_keys)!=signature_key(*typeuse,type_keys): raise ValueError('inline signature does not match type use')
            else:
                params,results=[list(x) for x in typeuse]
                names={name:idx+len(params) for name,idx in names.items()}
        parser=InstructionText(names,fnames,gnames,signatures,tnames,dnames,table_names,enames)
        code=parser.sequence(body)
        module.functions.append(Function(params,results,local_types,code))
    memories=[x for x in fields if x[0]=='memory']
    if len(memories)>1: raise NotImplementedError('multiple memories unsupported')
    mnames=identifiers(memories)
    module.has_memory=bool(memories)
    if memories:
        vals=memories[0][1:]
        if vals and isinstance(vals[0],str) and vals[0].startswith('$'): vals=vals[1:]
        limits=[]
        for v in vals:
            if isinstance(v,list) and v and v[0]=='export': continue
            elif isinstance(v,str): limits.append(integer(v))
            else: raise NotImplementedError('unsupported memory declaration')
        if not 1<=len(limits)<=2: raise ValueError('memory requires minimum and optional maximum')
        minimum=limits[0]; maximum=limits[1] if len(limits)==2 else max(16,minimum)
        if not 0<=minimum<=maximum<=256: raise ValueError('memory declaration exceeds supported limits')
        module.initial_pages, module.maximum_pages=minimum,maximum
    for g in global_fields:
        vals=g[1:]
        if vals and isinstance(vals[0],str) and vals[0].startswith('$'): vals=vals[1:]
        while vals and isinstance(vals[0],list) and vals[0] and vals[0][0]=='export':
            vals=vals[1:]
        if len(vals)<2: raise ValueError('invalid global declaration')
        typ=vals[0]
        mutable=isinstance(typ,list) and bool(typ) and typ[0]=='mut'
        if mutable:
            if len(typ)!=2 or typ[0]!='mut': raise ValueError('invalid global mutability')
            typ=typ[1]
        typ=value_type(typ,tnames)
        value=initializer(vals[1:],typ,('global',len(module.globals)))
        module.global_types.append(typ);module.mutable.append(mutable);module.globals.append(value)
    # Collect exports in module-field order, preserving default entry selection.
    export_kinds={'func':0,'table':1,'memory':2,'global':3}
    export_indices={kind:0 for kind in export_kinds}
    for x in fields:
        if x[0] in export_kinds:
            kind=x[0];idx=export_indices[kind];export_indices[kind]+=1
            for item in x[1:]:
                if isinstance(item,list) and item and item[0]=='export':
                    inline_export(item,export_kinds[kind],idx)
        elif x[0]=='export':
            if len(x)!=3 or not isinstance(x[2],list) or len(x[2])!=2:
                raise ValueError('export requires a name and a two-item descriptor')
            kind,target=x[2]
            if kind=='func': export(x[1],0,index(target,fnames))
            elif kind=='global': export(x[1],3,index(target,gnames))
            elif kind=='memory': export(x[1],2,index(target,mnames))
            elif kind=='table': export(x[1],1,index(target,table_names))
            else: raise NotImplementedError('unsupported export kind')
        elif x[0]=='start':
            if module.start is not None:raise ValueError('duplicate start function')
            if len(x)!=2:raise ValueError('start requires exactly one function index')
            target=index(x[1],fnames)
            if target>=len(module.functions):raise ValueError('invalid start function index')
            fn=module.functions[target]
            if fn.params or fn.results:raise ValueError('start function must have no parameters or results')
            module.start=target
        elif x[0]=='elem':
            vals=x[1:]
            explicit_table=False;table_index=0
            if vals and isinstance(vals[0],str) and vals[0].startswith('$'):vals=vals[1:]
            if vals and isinstance(vals[0],list) and vals[0] and vals[0][0]=='table':
                explicit_table=True
                if len(vals[0])!=2:raise ValueError('element table use requires one index')
                table_index=index(vals[0][1],table_names)
                vals=vals[1:]
            mode='passive';element_offset=0
            if vals and vals[0]=='declare':mode='declarative';vals=vals[1:]
            elif vals and isinstance(vals[0],list) and (not vals[0] or vals[0][0]!='ref'):
                mode='active';element_offset=initializer_offset(vals[0],('elem',len(module.elements)));vals=vals[1:]
            expressions=bool(vals and (vals[0]=='funcref' or isinstance(vals[0],list) and vals[0] and vals[0][0]=='ref'))
            typ=value_type(vals[0],tnames) if expressions else 'funcref'
            if expressions:
                targets=[]
                for at,expression in enumerate(vals[1:]):
                    if isinstance(expression,list) and expression and expression[0]=='item':items=expression[1:]
                    else:items=[expression]
                    targets.append(initializer(items,typ,('element',len(module.elements),at)))
            else:
                if vals and vals[0]=='func':vals=vals[1:]
                elif mode!='active':raise NotImplementedError('function-index elements require func')
                targets=[index(v,fnames) for v in vals]
            if explicit_table and mode!='active':raise ValueError('a table use requires an active element offset')
            if any(target is not None and target>=len(module.functions) for target in targets):raise ValueError('invalid element function index')
            module.elements.append(ElementSegment(mode,element_offset,targets,expressions,table_index,typ))
            if mode=='active':
                if table_index>=len(module.tables):raise ValueError('element segment without table')
                table=module.tables[table_index].entries
                if not 0<=element_offset<=len(table)-len(targets):raise ValueError('element segment out of table bounds')
                table[element_offset:element_offset+len(targets)]=targets
        elif x[0]=='data':
            vals=x[1:]
            if vals and isinstance(vals[0],str) and vals[0].startswith('$'): vals=vals[1:]
            data_offset=None
            if vals and isinstance(vals[0],list):
                if not module.has_memory:raise ValueError('data segment without memory')
                data_offset=initializer_offset(vals[0],('data',len(module.segments)));vals=vals[1:]
            if any(not isinstance(v,TextString) for v in vals): raise ValueError('invalid data payload')
            module.segments.append((data_offset,b''.join(v.data for v in vals)))
    check_reference_indices(module)
    return module


class InstructionText:
    def __init__(self,locals_,functions,globals_,signatures=(),type_names=None,data_names=None,table_names=None,element_names=None):
        self.locals=locals_;self.functions=functions;self.globals=globals_; self.labels=[]
        self.signatures=signatures;self.type_names=type_names or {}
        self.data_names=data_names or {}
        self.table_names=table_names or {}
        self.element_names=element_names or {}

    def label(self,token):
        if str(token).startswith('$'):
            for depth,label in enumerate(reversed(self.labels)):
                if label==token:return depth
            raise ValueError(f'unknown label {token}')
        return integer(token)

    def header(self,items,pos):
        label=None
        if pos<len(items) and isinstance(items[pos],str) and items[pos].startswith('$'):
            label=items[pos];pos+=1
        params=[];results=[];typeuse=None;inline=False;phase=0
        order={'type':0,'param':1,'result':2}
        while pos<len(items) and isinstance(items[pos],list) and items[pos] and items[pos][0] in order:
            group=items[pos];pos+=1;kind=group[0]
            if order[kind]<phase:raise ValueError('out-of-order block signature')
            phase=order[kind]
            if kind=='type':
                if len(group)!=2 or typeuse is not None:raise ValueError('block type use requires one index and may not repeat')
                idx=index(group[1],self.type_names)
                if idx>=len(self.signatures):raise ValueError('block type index out of range')
                typeuse=self.signatures[idx]
            else:
                inline=True
                if any(isinstance(x,str) and x.startswith('$') for x in group[1:]):
                    raise NotImplementedError('named block parameters are unsupported')
                if len(group)>1:declaration(group,kind,params if kind=='param' else results,{},self.type_names)
        if typeuse is not None:
            if inline:
                keys=signature_keys(self.signatures)
                if signature_key(params,results,keys)!=signature_key(*typeuse,keys):raise ValueError('inline block signature does not match type use')
            params,results=typeuse
        if typeuse is None and not params and len(results)<=1 and not any(isinstance(t,ReferenceType) for t in results):
            typ=TYPES[results[0]] if results else 0x40
        else:typ=BlockType(tuple(params),tuple(results))
        return label,typ,pos

    def sequence(self,items):
        code,pos,stop=self._sequence(items,0,False)
        if pos!=len(items) or stop:raise ValueError('unmatched structured instruction')
        return code

    def _sequence(self,items,pos,nested):
        out=[]
        while pos<len(items):
            item=items[pos];pos+=1
            if isinstance(item,list): out.extend(self.folded(item));continue
            op=item
            if op in ('end','else'):
                if not nested: raise ValueError('unmatched '+op)
                return out,pos,op
            if op in ('block','loop','if'):
                label,typ,pos=self.header(items,pos); self.labels.append(label)
                body,pos,stop=self._sequence(items,pos,True)
                out.append((op,typ)); out.extend(body)
                if stop=='else':
                    if op!='if':raise ValueError('else outside if')
                    body,pos,stop=self._sequence(items,pos,True);out.append(('else',None));out.extend(body)
                if stop!='end':raise ValueError('missing end')
                if pos<len(items) and isinstance(items[pos],str) and items[pos].startswith('$'):
                    if items[pos]!=label:raise ValueError('end label mismatch')
                    pos+=1
                self.labels.pop();out.append(('end',None));continue
            instruction,pos=self.immediate(op,items,pos)
            out.append(instruction)
        return out,pos,None

    def immediate(self,op,items,pos):
        if op not in OPCODES or op=='select_t':raise NotImplementedError(f'unsupported instruction {op}')
        arg=None
        if op=='select' and pos<len(items) and isinstance(items[pos],list) and items[pos] and items[pos][0]=='result':
            group=items[pos]
            if len(group)!=2:raise NotImplementedError('typed select requires one i32/i64/funcref result')
            return ('select_t',value_type(group[1],self.type_names)),pos+1
        if op in ('local.get','local.set','local.tee','global.get','global.set','call','return_call','br','br_if','br_on_null','br_on_non_null','i32.const','i64.const','memory.init','data.drop','ref.func','elem.drop'):
            if pos>=len(items) or isinstance(items[pos],list):raise ValueError('missing immediate for '+op)
            token=items[pos];pos+=1
            if op.startswith('local.'):arg=index(token,self.locals)
            elif op.startswith('global.'):arg=index(token,self.globals)
            elif op in ('call','return_call','ref.func'):arg=index(token,self.functions)
            elif op in ('br','br_if','br_on_null','br_on_non_null'):arg=self.label(token)
            elif op in ('memory.init','data.drop'):arg=index(token,self.data_names)
            elif op=='elem.drop':arg=index(token,self.element_names)
            else:
                arg=integer_literal(token,int(op[1:3]))
        elif op=='ref.null':
            if pos>=len(items):raise ValueError('missing ref.null heap type')
            heap=heap_type(items[pos],self.type_names)
            arg=None if heap=='func' else heap
            pos+=1
        elif op in BULK_TABLE or op in ('table.get','table.set'):
            tokens=[]
            while pos<len(items) and isinstance(items[pos],str) and (items[pos].startswith('$') or items[pos][:1] in '+-0123456789'):
                tokens.append(items[pos]);pos+=1
            if op=='table.init':
                if not 1<=len(tokens)<=2:raise ValueError('table.init requires an element index and optional leading table index')
                arg=index(tokens[-1],self.element_names);tokens=tokens[:-1]
            maximum=2 if op=='table.copy' else 1
            if len(tokens)>maximum or op=='table.copy' and len(tokens)==1:raise ValueError('invalid table indices')
            indices=[index(token,self.table_names) for token in tokens]
            arg=TableUse(indices[0] if indices else 0,indices[1] if len(indices)>1 else 0,
                         arg if op=='table.init' else None)
        elif op in ('call_ref','return_call_ref'):
            if pos>=len(items):raise ValueError(op+' requires a type index')
            at=index(items[pos],self.type_names);pos+=1
            if at>=len(self.signatures):raise ValueError('reference call type index out of range')
            params,results=self.signatures[at];arg=BlockType(tuple(params),tuple(results))
        elif op in ('call_indirect','return_call_indirect'):
            table=0
            if pos<len(items) and isinstance(items[pos],TextString):raise ValueError('table index must be unquoted')
            if pos<len(items) and isinstance(items[pos],str) and (items[pos].startswith('$') or items[pos][:1] in '+-0123456789'):
                table=index(items[pos],self.table_names)
                pos+=1
            label,typ,pos=self.header(items,pos)
            if label is not None:raise ValueError('unexpected indirect-call label')
            arg=block_signature(typ)
            if table:arg=IndirectCall(arg.params,arg.results,table)
        elif op=='br_table':
            arg=[]
            while pos<len(items) and isinstance(items[pos],str) and (items[pos].startswith('$') or re.fullmatch(r'[+\-]?[0-9_]+',items[pos])):
                arg.append(self.label(items[pos]));pos+=1
            if not arg:raise ValueError('br_table requires a default target')
        elif op in MEMOPS.values():
            arg=0; align=None
            while pos<len(items) and isinstance(items[pos],str) and items[pos].startswith(('offset=','align=')):
                key,val=items[pos].split('=',1);val=integer(val);pos+=1
                if key=='offset':arg=val
                else:align=val
            natural=memory_bytes(op)
            if arg<0 or arg>0xffffffff or align is not None and (align<1 or align&(align-1) or align>natural):
                raise ValueError('invalid memory immediate')
        return (op,arg),pos

    def folded(self,items):
        if not items:raise ValueError('empty instruction expression')
        op=items[0]
        if op in ('block','loop','if'):
            label,typ,pos=self.header(items,1);body=items[pos:]
            if op=='if':
                then=next((i for i,x in enumerate(body) if isinstance(x,list) and x and x[0]=='then'),None)
                if then is None:raise ValueError('folded if requires then')
                condition=self.sequence(body[:then]);branches=body[then:]
                if len(branches)>2 or any(not isinstance(x,list) for x in branches):raise ValueError('invalid folded if')
                self.labels.append(label)
                out=condition+[('if',typ)]+self.sequence(branches[0][1:])
                if len(branches)==2:
                    if branches[1][0]!='else':raise ValueError('invalid folded else')
                    out += [('else',None)]+self.sequence(branches[1][1:])
                self.labels.pop();return out+[('end',None)]
            self.labels.append(label)
            out=[(op,typ)]+self.sequence(body);self.labels.pop()
            return out+[('end',None)]
        instruction,pos=self.immediate(op,items,1)
        operands=[]
        for expression in items[pos:]:
            if not isinstance(expression,list):raise ValueError('folded operands must be expressions')
            operands.extend(self.folded(expression))
        return operands+[instruction]


def memory_bytes(op):
    suffix=op.split('.',1)[1]
    found=re.search(r'(?:load|store)(8|16|32)',suffix)
    return int(found.group(1))//8 if found else int(op[1:3])//8


def unsigned_leb(n):
    if n<0:raise ValueError('negative unsigned LEB')
    out=bytearray()
    while True:
        b=n&127;n>>=7;out.append(b|(128 if n else 0))
        if not n:return bytes(out)


def signed_leb(n,width):
    n&=(1<<width)-1
    if n>>(width-1):n-=1<<width
    out=bytearray()
    while True:
        b=n&127;n>>=7
        done=(n==0 and not b&64) or (n==-1 and b&64)
        out.append(b if done else b|128)
        if done:return bytes(out)


def vector(items):
    return unsigned_leb(len(items))+b''.join(items)


def binary(module: Module) -> bytes:
    check_reference_indices(module)
    def sec(i,payload):return bytes([i])+unsigned_leb(len(payload))+payload
    def valtype(typ):
        if isinstance(typ,ReferenceType):
            return bytes([0x63 if typ.nullable else 0x64])+signed_leb(-16 if typ.heap=='func' else typ.heap,33)
        return bytes([TYPES[typ]])
    initializer_globals=list(zip(module.global_types,module.mutable,module.globals))
    def expr(typ,val,expression=None):
        # Preserve declarations while they still describe the resolved model.
        # Programmatic edits to values must also survive serialization.
        if expression is not None and expression.evaluate(typ,initializer_globals)==val:
            code=bytearray()
            for op,arg in expression.code:
                code.append(OPCODES[op])
                if op in ('i32.const','i64.const'):code+=signed_leb(arg,int(op[1:3]))
                elif op in ('global.get','ref.func'):code+=unsigned_leb(arg)
                elif op=='ref.null':code+=signed_leb(-16 if arg is None else arg,33)
            return bytes(code)+b'\x0b'
        if is_reference(typ):
            heap=typ.heap if isinstance(typ,ReferenceType) else 'func'
            return (b'\xd0'+signed_leb(-16 if heap=='func' else heap,33) if val is None else b'\xd2'+unsigned_leb(val))+b'\x0b'
        return bytes([OPCODES[typ+'.const']])+signed_leb(val,int(typ[1:]))+b'\x0b'
    # Indexed heaps use the source type-index space. Modules without indexed
    # references retain the previous compact structural type interning.
    indexed=any(isinstance(t,ReferenceType) and isinstance(t.heap,int) for t in declarations(module))
    indexed |= any(op=='ref.null' and arg is not None for fn in module.functions for op,arg in fn.code)
    indexed |= any(op=='ref.null' and arg is not None for expression in module.constant_expressions.values() for op,arg in expression.code)
    types=[(tuple(p),tuple(r)) for p,r in module.function_types] if indexed else []
    indices=[]
    for f in module.functions:
        signature=(tuple(f.params),tuple(f.results))
        if signature not in types:types.append(signature)
        indices.append(types.index(signature))
    for f in module.functions:
        for op,arg in f.code:
            if op in ('block','loop','if','call_indirect','return_call_indirect','call_ref','return_call_ref') and isinstance(arg,BlockType):
                signature=(arg.params,arg.results)
                if signature not in types:types.append(signature)
    out=b'\0asm\x01\0\0\0'
    if types:out+=sec(1,vector([b'\x60'+vector([valtype(t) for t in p])+vector([valtype(t) for t in r]) for p,r in types]))
    if indices:out+=sec(3,vector([unsigned_leb(i) for i in indices]))
    if module.tables:
        definitions=[]
        for i,table in enumerate(module.tables):
            expression=module.constant_expressions.get(('table',i))
            definition=valtype(table.element_type)+bytes([int(table.maximum is not None)])+unsigned_leb(len(table.entries))
            if table.maximum is not None:definition+=unsigned_leb(table.maximum)
            if expression is not None:definition=b'\x40\x00'+definition+expr(table.element_type,expression.evaluate(table.element_type),expression)
            definitions.append(definition)
        out+=sec(4,vector(definitions))
    has_memory=getattr(module,'has_memory',False) or module.maximum_pages or module.initial_pages
    if any(offset is not None for offset,_ in module.segments) and not has_memory:raise ValueError('data segment without memory')
    if has_memory:
        out+=sec(5,vector([b'\x01'+unsigned_leb(module.initial_pages)+unsigned_leb(module.maximum_pages)]))
    if module.globals:
        out+=sec(6,vector([valtype(t)+bytes([int(m)])+expr(t,v,module.constant_expressions.get(('global',i)))
                           for i,(t,m,v) in enumerate(zip(module.global_types,module.mutable,module.globals))]))
    if module.exports:
        out+=sec(7,vector([unsigned_leb(len(n.encode('utf-8')))+n.encode('utf-8')+bytes([kind])+unsigned_leb(i) for n,(kind,i) in module.exports.items()]))
    if module.start is not None:out+=sec(8,unsigned_leb(module.start))
    if module.elements:
        elements=[]
        for element_index,element in enumerate(module.elements):
            offset_expr=module.constant_expressions.get(('elem',element_index))
            if element.expressions:
                explicit=element.table!=0 or element.element_type!='funcref'
                head=((b'\x06'+unsigned_leb(element.table)+expr('i32',element.offset,offset_expr)+valtype(element.element_type) if explicit else
                       b'\x04'+expr('i32',element.offset,offset_expr)) if element.mode=='active' else bytes([5 if element.mode=='passive' else 7])+valtype(element.element_type))
                payload=[expr(element.element_type,target,module.constant_expressions.get(('element',element_index,i)))
                         for i,target in enumerate(element.functions)]
            else:
                head=((b'\x02'+unsigned_leb(element.table)+expr('i32',element.offset,offset_expr)+b'\x00' if element.table else
                       b'\x00'+expr('i32',element.offset,offset_expr)) if element.mode=='active' else bytes([1 if element.mode=='passive' else 3,0]))
                payload=[unsigned_leb(i) for i in element.functions]
            elements.append(head+vector(payload))
        out+=sec(9,vector(elements))
    elif module.tables:
        elements=[]
        for table_index,table in enumerate(module.tables):
            expression=module.constant_expressions.get(('table',table_index))
            initial=expression.evaluate('funcref') if expression is not None else None
            start=0;entries=[]
            for slot,target in enumerate(table.entries+[initial]):
                if target==initial:
                    if entries:
                        if None in entries or table.element_type!='funcref':
                            explicit=table_index!=0 or table.element_type!='funcref'
                            head=(b'\x06'+unsigned_leb(table_index)+expr('i32',start)+valtype(table.element_type) if explicit else b'\x04'+expr('i32',start))
                            payload=[expr(table.element_type,v) for v in entries]
                        else:
                            head=(b'\x02'+unsigned_leb(table_index)+expr('i32',start)+b'\x00' if table_index else b'\x00'+expr('i32',start))
                            payload=[unsigned_leb(v) for v in entries]
                        elements.append(head+vector(payload));entries=[]
                else:
                    if not entries:start=slot
                    entries.append(target)
        if elements:out+=sec(9,vector(elements))
    if any(op in ('memory.init','data.drop') for f in module.functions for op,_ in f.code):
        out+=sec(12,unsigned_leb(len(module.segments)))
    bodies=[]
    for f in module.functions:
        code=bytearray(vector([b'\x01'+valtype(t) for t in f.locals]))
        for op,arg in f.code:
            code.append(OPCODES[op])
            if op in ('block','loop','if'):
                if isinstance(arg,BlockType):code+=signed_leb(types.index((arg.params,arg.results)),33)
                elif isinstance(arg,ReferenceType):code+=valtype(arg)
                else:code.append(0x40 if arg is None else arg)
            elif op in ('local.get','local.set','local.tee','global.get','global.set','call','return_call','br','br_if','br_on_null','br_on_non_null','ref.func'):code+=unsigned_leb(arg)
            elif op in ('call_indirect','return_call_indirect'):code+=unsigned_leb(types.index((arg.params,arg.results)))+unsigned_leb(getattr(arg,'table',0))
            elif op in ('call_ref','return_call_ref'):code+=unsigned_leb(types.index((arg.params,arg.results)))
            elif op in ('table.get','table.set'):code+=unsigned_leb(table_operand(op,arg).table)
            elif op=='ref.null':code+=signed_leb(-16 if arg is None else arg,33)
            elif op=='select_t':code+=b'\x01'+valtype(arg)
            elif op.endswith('.const'):code+=signed_leb(arg,int(op[1:3]))
            elif op=='br_table':code+=vector([unsigned_leb(x) for x in arg[:-1]])+unsigned_leb(arg[-1])
            elif op in MEMOPS.values():code+=unsigned_leb(memory_bytes(op).bit_length()-1)+unsigned_leb(arg)
            elif op in ('memory.size','memory.grow'):code+=b'\x00'
            elif op in BULK_TABLE:
                code+=unsigned_leb(BULK_TABLE[op])
                use=table_operand(op,arg)
                if op=='elem.drop':code+=unsigned_leb(arg)
                else:
                    if op=='table.init':code+=unsigned_leb(use.element)
                    code+=unsigned_leb(use.table)
                    if op=='table.copy':code+=unsigned_leb(use.source)
            elif op in BULK_MEMORY:
                code+=unsigned_leb(BULK_MEMORY[op])
                if op in ('memory.init','data.drop'):code+=unsigned_leb(arg)
                code+=b'\x00'*(2 if op=='memory.copy' else 0 if op=='data.drop' else 1)
        code.append(0x0b);bodies.append(unsigned_leb(len(code))+code)
    if bodies:out+=sec(10,vector(bodies))
    if module.segments:
        out+=sec(11,vector([(b'\x01' if off is None else b'\0'+expr('i32',off,module.constant_expressions.get(('data',i))))+
                            unsigned_leb(len(payload))+payload for i,(off,payload) in enumerate(module.segments)]))
    return out


def load(path: str | Path) -> tuple[Module,bytes]:
    path=Path(path)
    if path.suffix.lower()=='.wat':
        return load_text(path.read_text(encoding='utf-8'))
    return _load_data(path.read_bytes())


def load_text(text: str) -> tuple[Module,bytes]:
    """Assemble WAT and validate the resulting WebAssembly bytes."""
    return _load_data(binary(parse_text(text)))


def _load_data(data: bytes) -> tuple[Module,bytes]:
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'module.wasm';p.write_bytes(data);module=load_binary(p)
    return module,data
