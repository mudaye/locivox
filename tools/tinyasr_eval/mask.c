// Makes the CPU look like it has AVX2 and no AVX-512, VNNI or AMX, as an i5-7200U does.
#define _GNU_SOURCE
#include <signal.h>
#include <ucontext.h>
#include <unistd.h>
#include <sys/syscall.h>
#include <cpuid.h>
#include <string.h>
#include <stdlib.h>
static void sw(long on){ long r; __asm__ volatile("syscall":"=a"(r):"a"(158L),"D"(0x1012L),"S"(on):"rcx","r11","memory"); }
static void h(int s, siginfo_t*i, void*c){
  greg_t*g=((ucontext_t*)c)->uc_mcontext.gregs; unsigned char*p=(void*)g[REG_RIP];
  if(p[0]!=0x0f||p[1]!=0xa2){ signal(SIGSEGV,SIG_DFL); return; }
  unsigned L=g[REG_RAX],S=g[REG_RCX],a,b,cc,d; sw(1); __cpuid_count(L,S,a,b,cc,d); sw(0);
  if(L==7&&S==0){ a=0; b&=~(1u<<16|1u<<17|1u<<21|1u<<26|1u<<27|1u<<28|1u<<30|1u<<31); cc&=~(1u<<1|1u<<6|1u<<8|1u<<9|1u<<10|1u<<11|1u<<12|1u<<14); d&=~(1u<<2|1u<<3|1u<<8|1u<<22|1u<<23|1u<<24|1u<<25); }
  else if(L==7){a=b=cc=d=0;}
  g[REG_RAX]=a;g[REG_RBX]=b;g[REG_RCX]=cc;g[REG_RDX]=d;g[REG_RIP]+=2;
}
__attribute__((constructor)) static void init(void){ struct sigaction x; memset(&x,0,sizeof x); x.sa_sigaction=h; x.sa_flags=SA_SIGINFO|SA_NODEFER; sigaction(SIGSEGV,&x,0); sw(0); }
