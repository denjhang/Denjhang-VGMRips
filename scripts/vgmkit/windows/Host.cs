using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.Threading;
using System.Diagnostics;
class Host {
    [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)]static extern IntPtr LoadLibraryEx(string path, IntPtr reserved, uint flags);
    [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Ansi,ExactSpelling=true)]static extern IntPtr GetProcAddress(IntPtr mod,string name);
    [DllImport("kernel32.dll")]static extern bool FreeLibrary(IntPtr mod);
    [DllImport("kernel32.dll")]static extern uint SetErrorMode(uint bits);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]static extern IntPtr CreateWindowEx(uint exstyle,string cls,string name,uint style,int x,int y,int w,int h,IntPtr owner,IntPtr menu,IntPtr instance,IntPtr data);
    [DllImport("user32.dll")]static extern bool DestroyWindow(IntPtr hwnd);
    [DllImport("user32.dll")]static extern bool PeekMessage(out Msg msg,IntPtr hwnd,uint lo,uint hi,uint remove);
    [StructLayout(LayoutKind.Sequential)]struct Msg {
        public IntPtr hwnd;public uint message;public IntPtr wparam;public IntPtr lparam;public uint time;public int x,y;public uint lPrivate;
    }
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]delegate IntPtr Entry();
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]delegate void Void();
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]delegate int Call0();
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]delegate int Call1(int a);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]delegate int Call2(int a,int b);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]delegate int Call3(int a,int b,int c);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]delegate int Call4(int a,int b,int c,int d);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]delegate int Call5(int a,int b,int c,int d,int e);
    static readonly List<Delegate> refs=new List<Delegate>();
    static void set(IntPtr p,int n,Delegate del){refs.Add(del);Marshal.WriteIntPtr(p,n*4,Marshal.GetFunctionPointerForDelegate(del));}
    static T get<T>(IntPtr p,int n){return (T)(object)Marshal.GetDelegateForFunctionPointer(Marshal.ReadIntPtr(p,4*n),typeof(T));}
    static int rate,channels,bits,frames,count,peak,last,regions,previous=-10;
    static long energy, clipped;
    static bool capture;
    // Winamp's input and output tables use the 32-bit ABI. Keep the
    // original render offsets across Flush for sample-aligned comparisons.
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void DoSeek(int ms);
    static DoSeek setter;
    static int[] targets = new int[0];
    static int at = 0, next = 31752;
    static int Flush(int ms) {
        Console.WriteLine("FLUSH {0} {1}", ms, frames);
        next = frames + rate;
        return 0;
    }
    static volatile bool tooLong;
    static volatile string ioError;
    static BinaryWriter sink;
    static byte[] transfer=new byte[131072];
    static void Header(int bytes) {
        // Raw 16-bit little-endian stereo PCM, exactly as sent to the output plugin.
        sink.Seek(0,SeekOrigin.Begin);
        sink.Write(0x46464952);sink.Write(36+bytes);sink.Write(0x45564157);
        sink.Write(0x20746d66);sink.Write(16);sink.Write((short)1);
        sink.Write((short)channels);sink.Write(rate);sink.Write(rate*channels*bits/8);
        sink.Write((short)(channels*bits/8));sink.Write((short)bits);
        sink.Write(0x61746164);sink.Write(bytes);
    }
    static int[] offsets=new int[30],levels=new int[30],regionTime=new int[30],regionPeak=new int[30];
    static int OpenAudio(int hz,int n,int depth,int bl,int pb) {
        rate=hz;channels=n;bits=depth;
        Console.WriteLine("Format {0} Hz, {1} channels, {2} bits",hz,n,depth);
        if(capture){
            if(hz!=44100||n!=2||depth!=16){Console.WriteLine("WAV capture requires stereo 44.1k/16");return -1;}
            try{
                sink=new BinaryWriter(new FileStream("output.wav",FileMode.CreateNew,FileAccess.Write,FileShare.None,131072));
                Header(0);
            }catch(IOException e){ioError=e.Message;return -1;}
        }
        return hz>0&&n>0&&n<=8&&(depth==8||depth==16||depth==24||depth==32)?0:-1;
    }
    static int WriteAudio(int addr,int n) {
        int bytes=bits/8; IntPtr data=new IntPtr(addr);
        if(ioError!=null||tooLong)return 1;
        if(frames>=1200L*rate){tooLong=true;return 1;}
        if(n<0||n%(bytes*channels)!=0){ioError="Unaligned PCM chunk";return 1;}
        if(n>transfer.Length)transfer=new byte[n];
        if(n==0)return 0;
        Marshal.Copy(data,transfer,0,n);
        if(capture) {
            try{sink.Write(transfer,0,n);}
            catch(IOException e){ioError=e.Message;return 1;}
        }
        for(int pos=0;pos+bytes*channels<=n;frames++) {
            int mx=0;
            for(int c=0;c<channels;c++,pos+=bytes) {
                int sample=0;
                for(int j=0;j<bytes;j++)sample|=transfer[pos+j]<<(8*j);
                if(bytes==1)sample^=128;
                int value=(sample<<(32-bits))>>16;
                if(value==32767||value==-32768)clipped++;
                energy+=(long)value*value;
                mx=Math.Max(mx,Math.Abs(value));
            }
            if(mx==0)continue;
            if(count<30){offsets[count]=frames;levels[count]=mx;}
            if(frames-previous>8)regions++;
            if(regions<=30&&mx>regionPeak[regions-1]){
                regionTime[regions-1]=frames;regionPeak[regions-1]=mx;
            }
            previous=frames;count++;last=frames;peak=Math.Max(peak,mx);
        }
        if (frames >= next && at < targets.Length) {
            next = int.MaxValue;
            setter(targets[at++]);
        }
        return 0;
    }
    static int TimeMs(){return rate>0?(int)((long)frames*1000/rate):0;}
    static int Main(string[] args) {
        if(IntPtr.Size!=4)return 1;
        capture=Array.IndexOf(args,"--wav")>=0;
        SetErrorMode(3);
        IntPtr zero=IntPtr.Zero;
        IntPtr mod=LoadLibraryEx(Path.GetFullPath("in_vgm.dll"),zero,0x900);
        if(mod==zero){Console.WriteLine("Load failed "+Marshal.GetLastWin32Error());return 3;}
        IntPtr addr=GetProcAddress(mod,"winampGetInModule2");
        if(addr==zero)return 4;
        IntPtr input=((Entry)Marshal.GetDelegateForFunctionPointer(addr,typeof(Entry)))();
        int ver=Marshal.ReadInt32(input);
        Console.WriteLine("Plugin {0}, interface 0x{1:x}",Marshal.PtrToStringAnsi(Marshal.ReadIntPtr(input,4)),ver);
        if((ver&~0x0f000000)!=0x100)return 5;
        IntPtr wnd=CreateWindowEx(0,"STATIC","",0,0,0,0,0,new IntPtr(-3),zero,zero,zero);
        if(wnd==zero)return 6;
        IntPtr output=Marshal.AllocHGlobal(20*4);
        for(int i=0;i<20;i++)Marshal.WriteIntPtr(output,4*i,zero);
        Marshal.WriteInt32(output,0,0x10);Marshal.WriteIntPtr(output,3*4,wnd);
        set(output,9,new Call5(OpenAudio));set(output,10,new Void(()=>{}));
        set(output,11,new Call2(WriteAudio));set(output,12,new Call0(()=>131072));
        set(output,13,new Call0(()=>0));
        for(int i=14;i<=17;i++)set(output,i,new Call1(a=>0));
        if (Array.IndexOf(args, "--seek") >= 0) {
            targets = Array.ConvertAll(File.ReadAllLines("seek.txt"), int.Parse);
            setter = get<DoSeek>(input,21);
            set(output,17,new Call1(Flush));
        }
        set(output,18,new Call0(TimeMs));set(output,19,new Call0(TimeMs));
        Marshal.WriteIntPtr(input,2*4,wnd);Marshal.WriteIntPtr(input,3*4,mod);Marshal.WriteIntPtr(input,37*4,output);
        set(input,24,new Call2((a,b)=>0));set(input,25,new Void(()=>{}));
        set(input,26,new Call4((a,b,c,d)=>0));set(input,27,new Call0(()=>0));
        set(input,28,new Call3((a,b,c)=>0));set(input,29,new Call4((a,b,c,d)=>0));
        set(input,30,new Call2((a,b)=>0));set(input,31,new Call2((a,b)=>0));
        set(input,32,new Call2((a,b)=>0));set(input,33,new Call0(()=>0));
        set(input,34,new Call5((a,b,c,d,e)=>b));set(input,36,new Call4((a,b,c,d)=>0));
        get<Void>(input,9)();
        Console.WriteLine("Init OK, extensions "+Marshal.PtrToStringAnsi(Marshal.ReadIntPtr(input,4*4)));
        string path=Path.GetFullPath("test.vgm");
        IntPtr file=ver==0x100?Marshal.StringToHGlobalAnsi(path):Marshal.StringToHGlobalUni(path);
        int result=get<Call1>(input,14)(file.ToInt32());
        Console.WriteLine("Play "+result);bool ended=false;
        if(result==0){
            Stopwatch clock=Stopwatch.StartNew();
            while(!ended&&ioError==null&&!tooLong&&clock.ElapsedMilliseconds<600000) {
                Msg msg;while(PeekMessage(out msg,wnd,0,0,1))if(msg.message==0x402)ended=true;
                if(!ended)Thread.Sleep(5);
            }
            get<Void>(input,18)();
            Console.WriteLine("EOF={0} frames={1} nonzero={2} peak={3} last={4} energy={5}",ended,frames,count,peak,last,energy);
            Console.WriteLine("ElapsedMs={0} fullScaleSamples={1}",clock.ElapsedMilliseconds,clipped);
            Console.Write("Nonzero:");for(int i=0;i<count&&i<30;i++)Console.Write(" {0}:{1}",offsets[i],levels[i]);
            Console.Write("\nRegion peaks ({0}):",regions);for(int i=0;i<regions&&i<30;i++)Console.Write(" {0}:{1}",regionTime[i],regionPeak[i]);
            Console.WriteLine();
        }
        if(sink!=null) {
            Header(frames*channels*(bits/8));
            sink.Dispose();
        }
        if(tooLong)Console.Error.WriteLine("Exceeded 1200 seconds of output, check looping");
        if(ioError!=null)Console.Error.WriteLine(ioError);
        get<Void>(input,10)();
        DestroyWindow(wnd);Marshal.FreeHGlobal(file);Marshal.FreeHGlobal(output);FreeLibrary(mod);
        Console.WriteLine("Quit OK");
        return result!=0?8:(!ended||frames==0||tooLong||ioError!=null)?9:count==0?10:0;
    }
}
