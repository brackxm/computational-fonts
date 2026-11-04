// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Real Itanium C++ local-static destruction and explicit DSO finalization.
extern "C" int __cxa_atexit(void (*)(void *),void *,void *);
extern "C" void __cxa_finalize(void *);
extern "C" void *__dso_handle;
static unsigned state,first_value,second_value;
static char first_dso,second_dso;

static void record(void *p){state=state*10+*static_cast<unsigned *>(p);}
struct Item {
 unsigned value;
 explicit Item(unsigned n):value(n){}
 ~Item(){record(&value);}
};

extern "C" unsigned local_cleanup(unsigned a,unsigned b){
 static Item first(a),second(b);
 __cxa_finalize(&__dso_handle);
 return state;
}
extern "C" unsigned conditional_cleanup(unsigned which,unsigned a,unsigned b){
 static Item first(a);
 if(which){static Item second(b);}
 __cxa_finalize(&__dso_handle);
 return state;
}
extern "C" unsigned scoped_cleanup(unsigned which,unsigned a,unsigned b){
 first_value=a;second_value=b;
 __cxa_atexit(record,&first_value,&first_dso);
 __cxa_atexit(record,&second_value,&second_dso);
 void *dso=which?static_cast<void *>(&first_dso):static_cast<void *>(&second_dso);
 __cxa_finalize(dso);
 __cxa_finalize(dso);
 return state;
}
static void outer_cleanup(void *p){
 record(p);
 __cxa_atexit(record,&second_value,&__dso_handle);
 __cxa_finalize(&__dso_handle);
}
extern "C" unsigned nested_cleanup(unsigned a,unsigned b){
 first_value=a;second_value=b;
 __cxa_atexit(record,&first_value,&__dso_handle);
 __cxa_atexit(outer_cleanup,&first_value,&__dso_handle);
 __cxa_finalize(&__dso_handle);
 return state;
}
struct Checked {
 unsigned value;
 explicit Checked(unsigned n):value(n){}
 ~Checked(){if(value==~0U)__builtin_trap();state=value+100;}
};
extern "C" unsigned automatic_cleanup(unsigned value){
 static Checked item(value);
 return value^7;
}
