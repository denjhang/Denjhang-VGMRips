#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include "z80/z80.h"
enum { FRAME=59736 };
static z80 cpu;
static uint8_t ram[8192],cart[0x400000];
static unsigned bank,reg,port,armed;
static uint64_t next_timer,next_b;
/* One timer B unit = 16*144 YM clocks, or 5376 fifths of a Z80 cycle. */
static unsigned period_b=256*5376,armed_b;
static unsigned timed,loop_tick,loop_at,finished;
static int prevmode=-1,prevdac=-1;
static unsigned fm,dac,psg,keyon,changed,loops;
static int start=-1,loopframe=-1,frameno;
static FILE *logfile;
static int word(int i){return ram[i]|ram[i+1]<<8;}
static void put(int i,int v){ram[i]=v;ram[i+1]=v>>8;}
static void die(const char *msg){fprintf(stderr,"%s: pc=%04X frame=%d cyc=%lu bank=%x status=%x played=%d\n",msg,cpu.pc,frameno,cpu.cyc,bank,ram[0x102],word(0x165));exit(1);}
static void emit(int cmd,int addr,int data){
    if(start<0)return;
    uint32_t row[2]={(uint32_t)(cpu.cyc-start), (cmd<<16)|(addr<<8)|data};
    fwrite(row,8,1,logfile);
}
static uint8_t read_z(void *unused,uint16_t a){
    if(a<0x4000)return ram[a&8191];
    if(a>=0x8000){
        unsigned pos=(bank<<15)|(a&0x7fff);
        if(pos>=sizeof(cart))die("Outside mapped ROM");
        cpu.cyc+=3;
        return cart[pos];
    }
    if(a>=0x4000 && a<0x4004)return (armed && cpu.cyc*5ull>=next_timer) |
        ((armed_b && cpu.cyc*5ull>=next_b)<<1);
    return 0xff;
}
static void write_z(void *unused,uint16_t a,uint8_t v){
    if(a<0x4000){
        a&=8191;
        if(a==0x162 && v==1 && ram[a]==2){loops++;loopframe=frameno;}
        ram[a]=v;
        if(timed && a==0x166 && start>=0){
            /* This driver can execute several song ticks per video frame. */
            if(word(0x165)==loop_tick+1)loop_at=cpu.cyc-start;
            if(loops)finished=cpu.cyc-start;
        }
    }else if(a>=0x4000 && a<0x4004){
        if(!(a&1)){port=(a&2)>>1;reg=v;return;}
        if((a&2)!=2*port)return;
        if(!port && reg==0x26){
            period_b=(256-v)*5376;
            if(timed)return;
        }
        if(!port && reg==0x27){
            if(!armed_b && (v&2))next_b=cpu.cyc*5ull+period_b;
            armed_b=v&2;
            if(armed_b && (v&32))while(next_b<=cpu.cyc*5ull)next_b+=period_b;
            if(!armed && (v&1))next_timer=cpu.cyc*5ull+1344;
            armed=v&1;
            if(armed && (v&16)){
                while(next_timer<=cpu.cyc*5ull)next_timer+=1344;
            }
            v&=0xc0;
            if(prevmode==v)return;
            prevmode=v;
        }
        if(!port && reg==0x2a){
            dac++;
            if(v==prevdac)return;
            prevdac=v;changed++;
        }else{
            fm++;
            if(!port && reg==0x28 && (v&0xf0))keyon++;
        }
        emit(0x52+port,reg,v);
    }else if(a==0x6000||a==0x6001){
        bank=(bank>>1)|((v&1)<<8);
    }else if(a==0x7f11){psg++;emit(0x50,0,v);}
    else die("unhandled Z80 write");
}
static void run(unsigned end){
    while(cpu.cyc<end && !finished)z80_step(&cpu);
}
static void tick(unsigned pos){
    z80_gen_int(&cpu,255);
    run(pos+228);cpu.int_pending=0;
    run(pos+FRAME);
}
int main(int argc,char **argv){
    if(argc!=8 && argc!=9)return 2;
    int id=atoi(argv[1]),offset=atoi(argv[2]),intro=atoi(argv[3]),frames=atoi(argv[4]),shortlen=atoi(argv[5]);
    char path[64];
    int addr=argc==9?atoi(argv[8]):0x11b100;
    timed=argc==9;loop_tick=intro;
    FILE *f=fopen(argv[7],"rb");assert(f);
    int len=fread(cart,1,sizeof(cart),f);fclose(f);
    assert(addr>=0 && addr<=len-1024 && cart[addr]==0x10 && (cart[addr+1]&0x0a)==0x0a);
    assert(offset>=0 && offset<len && atoi(argv[6])>=0 && atoi(argv[6])<len);
    f=fopen("driver.bin","rb");assert(f);
    size_t size=fread(ram,1,sizeof(ram),f);fclose(f);assert(size==8192);
    sprintf(path,"%03d.evt",id);logfile=fopen(path,"wb");assert(logfile);
    setvbuf(logfile,NULL,_IOFBF,262144);
    z80_init(&cpu);cpu.read_byte=read_z;cpu.write_byte=write_z;
    run(FRAME*2);
    if(ram[0x102]!=128)die("Driver not ready");
    for(int i=2;i<6;i++)tick(i*FRAME);
    uint8_t *x=cart+addr;
    int pcm_base=(addr>>8)+4;
    for(int i=0;i<252;i++){
        unsigned off=x[8+2*i]+256*x[9+2*i];
        if(off==65535)break;
        /* Some banks share samples stored after the song data. */
        assert((pcm_base+off)*256u<=(unsigned)len);
        put(0x1c00+i*2,pcm_base+off);
    }
    put(0x104,offset>>8);put(0x106,atoi(argv[6])>>8);
    if(argc==9)put(0x10e,256); /* SGDK XGM2 tempo at 60 Hz on NTSC */
    ram[0x108]=2;ram[0x100]=0x10;
    start=6*FRAME;
    prevmode=prevdac=-1;
    emit(0x52,0x22,0);emit(0x52,0x27,0);emit(0x52,0x2b,0);emit(0x52,0x2a,128);
    for(int i=0;i<4;i++)emit(0x50,0,0x9f+i*0x20);
    fm=dac=changed=psg=keyon=0;
    tick(start);
    if(!(ram[0x102]&16))die("No playback status");
    unsigned first=start+FRAME;
    unsigned loopcycle=0;
    for(frameno=0;frameno<(timed?frames*4:frames)+100;frameno++){
        unsigned pos=first+FRAME*frameno;
        if(word(0x165)==intro)loopcycle=pos-start;
        tick(pos);
        if((timed?finished:loops)||!(ram[0x102]&16))break;
    }
    if(timed){
        if(!finished||word(0x165)!=frames+1||!loop_at)die("Unexpected song tick count");
        loopcycle=loop_at;
    }
    printf("%03d: end=%d/%d elapsed=%d loop=%u skipped=%d FM=%u keys=%u PSG=%u DAC=%u/%u\n",id,frameno+1,frames,word(0x165),loopcycle/FRAME,ram[0x168],fm,keyon,psg,changed,dac);
    if(shortlen?(ram[0x102]&16):(!loops||!loopcycle))die("Unexpected end");
    uint32_t meta[2]={shortlen?0:loopcycle,timed?finished:FRAME*(frameno+2)};
    fwrite(meta,8,1,logfile);fclose(logfile);
}
