// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Itanium new/delete, array cookies and generated destructor calls.
using U=unsigned;
static U state;
struct Item {
 U value;
 Item():value(0){}
 explicit Item(U v):value(v){}
 ~Item(){state=state*10+value;}
};
__attribute__((noinline)) static Item *make_item(U value){return new Item(value);}
extern "C" U new_scalar(U value){
 state=0;Item *p=make_item(value);U result=p->value;delete p;return result+state;
}
__attribute__((noinline)) static Item *make_items(U value){return new Item[2]{Item(value),Item(value+1)};}
extern "C" U new_array(U value){
 state=0;Item *p=make_items(value);delete[] p;return state;
}
__attribute__((noinline)) static U *make_values(U v){return new U[4]{v,v+1,v+7,~v};}
extern "C" U new_values(U value,U index){U *p=make_values(value);U result=p[index&3];delete[] p;return result;}
struct alignas(32) Large {
 U value;
 ~Large(){state=state*10+value;}
};
__attribute__((noinline)) static Large *make_large(U value){return new Large{value};}
extern "C" U new_aligned(U value){
 state=0;Large *p=make_large(value);U result=p->value;delete p;return result+state;
}
__attribute__((noinline)) static Large *make_large_array(U value){return new Large[2]{{value},{value+1}};}
extern "C" U new_aligned_array(U value){
 state=0;Large *p=make_large_array(value);delete[] p;return state;
}
struct Base {
 U value;
 explicit Base(U v):value(v){}
 virtual ~Base(){state=state*10+value;}
};
struct Derived : Base {
 U extra;
 explicit Derived(U v):Base(v),extra(v+1){}
 ~Derived() override {state=state*10+extra;}
};
__attribute__((noinline)) static Base *make_polymorphic(U value,U which){
 return which?static_cast<Base *>(new Derived(value)):new Base(value);
}
extern "C" U new_virtual_delete(U value,U which){
 state=0;Base *p=make_polymorphic(value,which);delete p;return state;
}
