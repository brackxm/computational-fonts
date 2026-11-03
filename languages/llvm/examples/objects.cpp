// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Strict vtable pointers, placement construction, and runtime virtual dispatch.
using U=unsigned;
void* operator new(__SIZE_TYPE__,void*p) noexcept {return p;}
struct Base {U bias;virtual U run(U x){return bias+x;}};
struct Add:Base {
    Add(U b){bias=b;}
    __attribute__((noinline)) U run(U x) override {return x+bias;}
};
struct Xor:Base {
    Xor(U b){bias=b;}
    __attribute__((noinline)) U run(U x) override {return x^bias;}
};
extern "C" U virtual_dispatch(U which,U bias,U x){
    alignas(8) unsigned char storage[sizeof(Add)];
    Base*p=(which&1)?static_cast<Base*>(new(storage)Add(bias)):static_cast<Base*>(new(storage)Xor(bias));
    return p->run(x);
}
__attribute__((noinline)) U invoke(Base*p,U x){return p->run(x);}
extern "C" U virtual_reconstruct(U first,U second,U x){
    alignas(8) unsigned char storage[sizeof(Add)];
    Base*p=new(storage)Add(first);
    U old=invoke(p,x);
    p=new(storage)Xor(second);
    return old+invoke(p,x);
}
