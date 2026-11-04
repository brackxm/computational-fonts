// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Standard <new>, bounded null failure, and non-allocating placement forms.
#include <new>
using U=unsigned;
using Size=__SIZE_TYPE__;
static U state;
struct Item {
 U value;
 explicit Item(U v):value(v){}
 ~Item(){state=state*10+value;}
};
__attribute__((noinline)) static Item *make_item(U v){return new(std::nothrow) Item(v);}
extern "C" U nothrow_scalar(U value){
 state=0;Item *p=make_item(value);if(!p)return 7;
 U result=p->value;delete p;return result+state;
}
__attribute__((noinline)) static Item *make_items(U v){return new(std::nothrow) Item[2]{Item(v),Item(v+1)};}
extern "C" U nothrow_array(U value){
 state=0;Item *p=make_items(value);if(!p)return 7;
 delete[] p;return state;
}
struct alignas(32) Large {
 U value;
 ~Large(){state=state*10+value;}
};
__attribute__((noinline)) static Large *make_large(U v){return new(std::nothrow) Large{v};}
extern "C" U nothrow_aligned(U value){
 state=0;Large *p=make_large(value);if(!p)return 7;
 U result=p->value;delete p;return result+state;
}
__attribute__((noinline)) static char *request(Size n){return new(std::nothrow) char[n];}
extern "C" U nothrow_request(Size size){char *p=request(size);if(!p)return 7;delete[] p;return 1;}
extern "C" U placement_local(U value){
 state=0;alignas(Item) unsigned char storage[sizeof(Item)];
 Item *p=new(storage) Item(value);U result=p->value;p->~Item();return result+state;
}
extern "C" U placement_reuse(U value){
 state=0;Item *p=make_item(value);if(!p)return 7;
 p->~Item();p=new(p) Item(value+1);delete p;return state;
}
