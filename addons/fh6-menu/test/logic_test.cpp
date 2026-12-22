// Linux-test van de zoek-/pointerscanlogica: Windows-geheugen-API nagebootst met echte buffers.
#include <windows.h>
#include <winhttp.h>
#include <vector>
#include <string>
#include <cstring>
#include <cstdlib>
#include <cstdio>
#include <unistd.h>
#include <sys/stat.h>
static std::vector<std::pair<uintptr_t,size_t>> R; // regio's (gesorteerd)
static uintptr_t IMG; static int TYPE_IMG_IDX = 0;
SIZE_T VirtualQuery(LPCVOID a, MEMORY_BASIC_INFORMATION* m, SIZE_T) {
  uintptr_t x=(uintptr_t)a;
  for (size_t i=0;i<R.size();++i){ auto r=R[i];
    if (x < r.first){ m->BaseAddress=(void*)x; m->RegionSize=r.first-x; m->State=0; m->Protect=PAGE_NOACCESS; m->Type=0; return sizeof(*m);} 
    if (x < r.first+r.second){ m->BaseAddress=(void*)r.first; m->RegionSize=r.second; m->State=MEM_COMMIT; m->Protect=PAGE_READWRITE; m->Type=(r.first==IMG?MEM_IMAGE:MEM_PRIVATE); return sizeof(*m);} }
  m->BaseAddress=(void*)x; m->RegionSize=0x7FFFFFFF0000ull-x; m->State=0; m->Protect=PAGE_NOACCESS; m->Type=0; return sizeof(*m);
}
static bool ok(uintptr_t a,size_t n){ for(auto r:R) if(a>=r.first && a+n<=r.first+r.second) return true; return false; }
HANDLE GetCurrentProcess(){return 0;}
extern "C" BOOL K32EnumProcessModules(HANDLE,HMODULE*,DWORD,LPDWORD n){*n=0;return 0;}
BOOL ReadProcessMemory(HANDLE,LPCVOID a,LPVOID o,SIZE_T n,SIZE_T*g){ if(!ok((uintptr_t)a,n)){*g=0;return 0;} memcpy(o,a,n);*g=n;return 1;}
BOOL WriteProcessMemory(HANDLE,LPVOID a,LPCVOID i,SIZE_T n,SIZE_T*g){ if(!ok((uintptr_t)a,n)){*g=0;return 0;} memcpy(a,i,n);*g=n;return 1;}
HMODULE GetModuleHandleW(LPCWSTR){return (HMODULE)IMG;}
DWORD GetModuleFileNameW(HMODULE, LPWSTR b, DWORD){ wcscpy(b,L"./modlab_fh6_menu.addon64"); return 1;}
BOOL GetModuleHandleExW(DWORD, LPCWSTR, HMODULE*h){*h=0;return 0;}
void* GetProcAddress(HMODULE, LPCSTR){return nullptr;} HMODULE LoadLibraryW(LPCWSTR){return 0;}
HANDLE CreateThread(void*,SIZE_T,LPTHREAD_START_ROUTINE,LPVOID,DWORD,LPDWORD){return 0;}
void Sleep(DWORD){} DWORD GetTickCount(){return 0;} LONG InterlockedExchange(volatile LONG*p,LONG v){LONG o=*p;*p=v;return o;}
void AcquireSRWLockExclusive(PSRWLOCK){} void ReleaseSRWLockExclusive(PSRWLOCK){}
static std::string n(const wchar_t*w){std::string s; for(;*w;++w) s+=(char)*w; return s;}
BOOL MoveFileExW(LPCWSTR a,LPCWSTR b,DWORD){return rename(n(a).c_str(),n(b).c_str())==0;}
FILE* _wfopen(const wchar_t*p,const wchar_t*m){return fopen(n(p).c_str(),n(m).c_str());}
BOOL CreateDirectoryW(LPCWSTR p,void*){return mkdir(n(p).c_str(),0755)==0;}
BOOL WinHttpCrackUrl(LPCWSTR,DWORD,DWORD,URL_COMPONENTS*){return 0;} HINTERNET WinHttpOpen(LPCWSTR,DWORD,LPCWSTR,LPCWSTR,DWORD){return 0;}
BOOL WinHttpSetTimeouts(HINTERNET,int,int,int,int){return 0;} HINTERNET WinHttpConnect(HINTERNET,LPCWSTR,INTERNET_PORT,DWORD){return 0;}
HINTERNET WinHttpOpenRequest(HINTERNET,LPCWSTR,LPCWSTR,LPCWSTR,LPCWSTR,LPCWSTR*,DWORD){return 0;}
BOOL WinHttpSendRequest(HINTERNET,LPCWSTR,DWORD,LPVOID,DWORD,DWORD,ULONG_PTR){return 0;}
BOOL WinHttpReceiveResponse(HINTERNET,LPVOID){return 0;} BOOL WinHttpReadData(HINTERNET,LPVOID,DWORD,LPDWORD){return 0;} BOOL WinHttpCloseHandle(HINTERNET){return 0;}

#include "../modlab_fh6_menu.cpp"
std::vector<uint8_t> *g_test_world;

#define CHECK(c) do{ if(!(c)){ printf("FOUT: %s (regel %d)\n", #c, __LINE__); return 1;} else printf("ok: %s\n", #c);}while(0)
int main(){
  const size_t IS=0x10000, HS=0x100000;
  uint8_t* img=(uint8_t*)aligned_alloc(4096,IS); uint8_t* A=(uint8_t*)aligned_alloc(4096,HS); uint8_t* B=(uint8_t*)aligned_alloc(4096,HS);
  memset(img,0,IS); memset(A,0,HS); memset(B,0,HS);
  IMG=(uintptr_t)img;
  std::vector<std::pair<uintptr_t,size_t>> v={{(uintptr_t)img,IS},{(uintptr_t)A,HS},{(uintptr_t)B,HS}};
  std::sort(v.begin(),v.end()); R=v;
  // PE-header
  IMAGE_DOS_HEADER* d=(IMAGE_DOS_HEADER*)img; d->e_magic=IMAGE_DOS_SIGNATURE; d->e_lfanew=0x80;
  IMAGE_NT_HEADERS64* nt=(IMAGE_NT_HEADERS64*)(img+0x80); nt->Signature=IMAGE_NT_SIGNATURE; nt->FileHeader.TimeDateStamp=0x6650aaaa; nt->OptionalHeader.SizeOfImage=IS;
  // positie in A, plus een kopie (telemetriebuffer) elders in A
  float pos[3]={1234.5f, 87.25f, -4321.75f};
  uintptr_t target=(uintptr_t)A+0x500; memcpy((void*)target,pos,12); memcpy(A+0x9000,pos,12);
  // keten: img+0x2000 -> B ; B+0x80 -> target-0x30
  *(uintptr_t*)(img+0x2000)=(uintptr_t)B; *(uintptr_t*)(B+0x80)=target-0x30;
  unlink("./modlab-fh6-menu-found.txt");
  init_module();
  CHECK(g_exe_id=="6650aaaa-00010000");
  g_tele.ok=true; g_tele.x=pos[0]; g_tele.y=pos[1]; g_tele.z=pos[2]; g_tele.speed=0; g_tele.rpm=812;
  first_scan(K_POS);
  printf("  %s\n", g_s.msg.c_str());
  CHECK(g_s.cand.size()==2);
  CHECK(std::find(g_s.cand.begin(),g_s.cand.end(),target)!=g_s.cand.end());
  // verfijnen: de echte positie beweegt, de kopie niet
  float pos2[3]={1300.f, 90.f, -4400.f}; memcpy((void*)target,pos2,12);
  g_tele.x=pos2[0]; g_tele.y=pos2[1]; g_tele.z=pos2[2];
  next_scan();
  CHECK(g_s.cand.size()==1 && g_s.cand[0]==target);
  // pointerscan
  { Entry e; e.name="Positie"; e.kind=K_POS; e.addr=target; g_entries.push_back(e); }
  g_s.target=target; pointer_scan();
  printf("  %s\n", g_s.msg.c_str());
  CHECK(!g_s.chains.empty());
  for (auto&c:g_s.chains) printf("  keten: %s\n", chain_text(c).c_str());
  CHECK(g_s.chains[0].rva==0x2000 && g_s.chains[0].offs.size()==2 && g_s.chains[0].offs[0]==0x80 && g_s.chains[0].offs[1]==0x30);
  // opslaan, opnieuw laden, oplossen
  g_locs.push_back({"Thuis", 1.f, 2.f, 3.f});
  save_found();
  FILE*f=fopen("./modlab-fh6-menu-found.txt","r"); char buf[4096]; size_t r=fread(buf,1,sizeof(buf)-1,f); buf[r]=0; fclose(f); printf("%s", buf);
  g_entries.clear(); g_locs.clear(); load_found();
  CHECK(g_entries.size()==1 && g_locs.size()==1 && g_locs[0].name=="Thuis");
  resolve_all();
  CHECK(g_entries[0].addr==target);
  // teleport schrijft op de gevonden plek
  teleport(10.f, 20.f, 30.f); float now[3]; memcpy(now,(void*)target,12);
  CHECK(now[0]==10.f && now[1]==20.f && now[2]==30.f);
  // andere gameversie: regels blijven bewaard maar worden niet gebruikt
  nt->FileHeader.TimeDateStamp=0x66600000; init_module(); load_found();
  CHECK(g_entries.empty() && g_other_lines.size()>=1);
  // RPM zoeken: float 812 +/- 25
  *(float*)(B+0x400)=812.f; *(float*)(B+0x404)=5000.f;
  g_tele.rpm=812; first_scan(K_RPM); size_t c1=g_s.cand.size();
  *(float*)(B+0x400)=3500.f; g_tele.rpm=3500; next_scan();
  CHECK(c1>=1 && g_s.cand.size()==1 && g_s.cand[0]==(uintptr_t)B+0x400);
  // JSON
  std::string js="{\"status\":\"ok\",\"age_s\":0.1,\"car\":{\"ordinal\":3390,\"name\":\"Ford GT 2017\"},\"gear\":3,\"raw_rpm\":4321.5,\"raw_speed\":22.25,\"raw_x\":-1.5,\"raw_y\":2,\"raw_z\":3}";
  double x; CHECK(json_num(js,"raw_rpm",x) && x==4321.5); CHECK(json_str(js,"name")=="Ford GT 2017"); CHECK(json_num(js,"ordinal",x)&&x==3390);
  // camera zoeken: drietallen vlak bij de auto, dan verfijnen op hoger/gelijk
  { Entry e; e.name="Positie"; e.kind=K_POS; e.addr=target; g_entries.push_back(e); }
  float car[3]; memcpy(car,(void*)target,12);
  float cam1[3]={car[0]+5, car[1]+30, car[2]-8}, cam2[3]={car[0]-20, car[1]+3, car[2]+1}, far_[3]={car[0]+900, car[1], car[2]};
  uintptr_t ca=(uintptr_t)B+0x800, cb=(uintptr_t)B+0x900; memcpy((void*)ca,cam1,12); memcpy((void*)cb,cam2,12); memcpy(B+0xA00,far_,12);
  g_cam_busy=1; cam_first_thread(nullptr);
  bool has_a=false, has_b=false, has_far=false;
  for (auto&c:g_cam){ has_a|=c.a==ca; has_b|=c.a==cb; has_far|=c.a==(uintptr_t)B+0xA00; }
  CHECK(has_a && has_b && !has_far && g_cam_busy==0);
  size_t before=g_cam.size();
  cam1[1]+=12; memcpy((void*)ca,cam1,12);           // de drone vliegt omhoog
  g_cam_busy=1; cam_next_thread((LPVOID)(intptr_t)1);
  CHECK(g_cam.size()==1 && g_cam[0].a==ca && before>1);
  g_cam_busy=1; cam_next_thread((LPVOID)(intptr_t)0); // stilhangen: blijft
  CHECK(g_cam.size()==1);
  use_as_camera(ca);
  CHECK(cam_addr()==ca && pos_addr()==target);
  // kaart opnemen: raster en tegels
  g_satcfg.step=100; g_satcfg.xmin=0; g_satcfg.xmax=200; g_satcfg.zmin=0; g_satcfg.zmax=100; g_satcfg.settle=0;
  sat_start(nullptr,false,false);
  CHECK(g_sat.state==SAT_MOVE && g_sat.cols==3 && g_sat.rows==2);
  int rr,cc; g_sat.i=3; sat_rc(3,rr,cc); CHECK(rr==1 && cc==2); // slang: rij 1 loopt terug
  g_sat.i=0; sat_tick(nullptr);                       // naar vak 0: auto en camera geschreven
  float nowc[3]; memcpy(nowc,(void*)ca,12); CHECK(nowc[0]==0.f && nowc[2]==100.f);
  float nowp[3]; memcpy(nowp,(void*)target,12); CHECK(nowp[1]==nowc[1]+40);
  { std::vector<unsigned char> px(8*6*4,200); auto bmp=encode_tile(px.data(),8,6,1000,4); CHECK(bmp.size()==54+4*12 && bmp[0]=='B'); }
  g_sat.state=SAT_IDLE;
  // positie zonder telemetrie: stilstaan, bewegen, testen in helften met ja/nee
  g_tele.ok=false; g_entries.clear();
  float p1[3]={2222.5f, 50.5f, 3333.25f}, d1[3]={1500.5f, 10.5f, 1600.5f}, m1[3]={-700.5f, 5.5f, 800.25f};
  uintptr_t pa=(uintptr_t)A+0x500, da=(uintptr_t)B+0xB00, ma=(uintptr_t)B+0xC00;
  memcpy((void*)pa,p1,12); memcpy((void*)da,d1,12); memcpy((void*)ma,m1,12);
  { float in1[3]={100.f, 2.5f, 200.5f}; memcpy(B+0xD00,in1,12); } // geheel getal: geen positie
  g_nt_busy=1; nt_first_thread(nullptr);
  bool hp=false, hd=false, hi=false;
  for (auto&c:g_nt){ hp|=c.a==pa; hd|=c.a==da; hi|=c.a==(uintptr_t)B+0xD00; }
  CHECK(hp && hd && !hi && g_nt_busy==0);
  p1[0]+=40; p1[2]-=30; memcpy((void*)pa,p1,12); m1[0]+=25; memcpy((void*)ma,m1,12); // auto + een kopie bewegen
  g_nt_busy=1; nt_next_thread((LPVOID)(intptr_t)1);
  printf("  %s\n", g_nt_msg.c_str());
  CHECK(g_nt.size()==2 && ((g_nt[0].a==pa && g_nt[1].a==ma) || (g_nt[0].a==ma && g_nt[1].a==pa)));
  uintptr_t first=g_nt[0].a, second=g_nt[1].a; float fv[3]; memcpy(fv,(void*)first,12);
  g_nt_busy=1; nt_next_thread((LPVOID)(intptr_t)0); // stilgestaan: beide blijven
  CHECK(g_nt.size()==2);
  nt_test_start(1000);                               // test de eerste helft
  CHECK(g_nt_test.size()==1 && g_nt_test[0]==first && g_nt_asking);
  nt_test_tick(1100); float up[3]; memcpy(up,(void*)first,12); CHECK(up[1]==fv[1]+15);
  nt_answer(false); CHECK(g_nt.size()==2);           // nog bezig: antwoord telt niet
  nt_test_tick(1000+NT_TEST_MS); memcpy(up,(void*)first,12); CHECK(up[1]==fv[1] && g_nt_test.empty());
  nt_answer(false); CHECK(g_nt.size()==1 && g_nt[0].a==second && !g_nt_asking);
  nt_test_start(5000); nt_test_tick(5000+NT_TEST_MS); nt_answer(true);
  CHECK(g_nt.empty() && pos_addr()==second && g_cmd==C_PSCAN && g_s.target==second);
  g_cmd=C_NONE;
  // geen kandidaat verplaatst de auto (kopieen) -> als referentie gebruiken -> pseudo-telemetrie
  {
    g_entries.clear();
    float r1[3]={3001.5f, 12.5f, -2001.25f}; uintptr_t c1=(uintptr_t)B+0xF00, c2=(uintptr_t)A+0xF000;
    memcpy((void*)c1,r1,12); memcpy((void*)c2,r1,12);
    g_nt.clear(); g_nt.push_back({c1,r1[0],r1[2]}); g_nt.push_back({c2,r1[0],r1[2]});
    nt_test_start(100); nt_test_tick(100+NT_TEST_MS); nt_answer(false);
    nt_test_start(200); nt_test_tick(200+NT_TEST_MS); nt_answer(false);
    CHECK(g_nt.empty() && g_nt_last.size()==2);
    g_nt_busy=1; nt_ref_thread(nullptr); CHECK(g_nt_busy==0);
    CHECK(g_ref_addr==g_nt_last.size()*0+c1 || g_ref_addr==c2);
    CHECK(pos_addr()==g_ref_addr);
    g_tele.ok=false; Tele t=tele(); CHECK(t.ok && t.x==r1[0] && t.y==r1[1] && t.status=="ref");
    first_scan(K_POS);                                  // exacte zoekopdracht met de referentie: de andere kopie, niet de referentie zelf
    bool self=false, other=false; for (auto a:g_s.cand){ self|=a==g_ref_addr; other|=a==(g_ref_addr==c1?c2:c1); }
    CHECK(!self && other);
    g_ref_addr=0; g_entries.clear();
  }
  // kopie springt op 0 (Drone-modus): laatste geldige positie blijft
  {
    g_entries.clear(); uintptr_t pa=(uintptr_t)B+0x1000; float v[3]={812.5f,33.f,-95.5f}; memcpy((void*)pa,v,12);
    { Entry e; e.name="Positie"; e.kind=K_POS; e.addr=pa; g_entries.push_back(e); }
    car_cache_tick(); float z0[3]={0,0,0}; memcpy((void*)pa,z0,12);
    float out[3]; CHECK(car_pos(out) && out[0]==812.5f && out[2]==-95.5f);
    g_entries.clear();
  }
  // referentie kiezen: een kopie op 0 (werkbuffer) valt af, de meerderheid wint
  {
    uintptr_t k1=(uintptr_t)B+0x1100, k2=(uintptr_t)B+0x1110, k3=(uintptr_t)B+0x1120, k4=(uintptr_t)B+0x1130;
    float good[3]={4001.5f,7.5f,301.25f}, other[3]={-900.5f,7.5f,22.25f}, zero[3]={0,0,0};
    memcpy((void*)k1,zero,12); memcpy((void*)k2,other,12); memcpy((void*)k3,good,12); memcpy((void*)k4,good,12);
    CHECK(nt_pick_reference({k1,k2,k3,k4},3,0)==k3);
    CHECK(nt_pick_reference({k1},3,0)==0);
  }
  // groepsfilter: de auto + kopie verplaatsen samen, een andere auto (verkeer) anders
  {
    std::vector<NtCand> k; std::vector<float> d;
    for (int i=0;i<5;++i){ k.push_back({(uintptr_t)(0x1000+i*16),0,0}); d.push_back(40.f+i*0.3f); d.push_back(-30.f); } // auto + kopieen
    for (int i=0;i<3;++i){ k.push_back({(uintptr_t)(0x2000+i*16),0,0}); d.push_back(-200.f); d.push_back(15.f+i*50); } // verkeer
    nt_mode_filter(k,d);
    CHECK(k.size()==5 && k[0].a==0x1000);
  }
  // camera automatisch: helften 30 m hoger zetten, beeld vergelijken (nagebootst: het beeld volgt de y van ca)
  {
    static float y0; static uintptr_t CA; CA=ca; float cv[3]; memcpy(cv,(void*)ca,12); y0=cv[1];
    g_ac_grab=[](reshade::api::effect_runtime*, std::vector<uint8_t>&g){ float v[3]; memcpy(v,(void*)CA,12); g.assign(AC_GW*AC_GH, v[1]>y0+20?200:100); return true; };
    g_entries.clear(); g_cam.clear();
    for (int i=0;i<7;++i){ uintptr_t a=(uintptr_t)B+0xE00+i*16; float v[3]={10.f+i,20.f,30.f}; memcpy((void*)a,v,12); g_cam.push_back({a,{v[0],v[1],v[2]}}); }
    g_cam.insert(g_cam.begin()+5,{ca,{cv[0],cv[1],cv[2]}});
    g_cmd=C_NONE; ac_start(false); CHECK(g_ac_request==1);
    int n=0; ac_tick(nullptr); CHECK(ac_running());
    while (ac_running() && n<1000){ ac_tick(nullptr); ++n; }
    printf("  %s (%d beelden)\n", g_cam_msg.c_str(), n);
    CHECK(!ac_running() && cam_addr()==ca && g_cmd==C_PSCAN && g_s.target==ca);
    float after[3]; memcpy(after,(void*)ca,12); CHECK(after[1]==y0);           // teruggezet
    float o0[3]; memcpy(o0,(void*)((uintptr_t)B+0xE00),12); CHECK(o0[1]==20.f); // andere ook
    // niemand beweegt het beeld -> stopt netjes
    g_ac_grab=[](reshade::api::effect_runtime*, std::vector<uint8_t>&g){ g.assign(AC_GW*AC_GH,100); return true; };
    g_cmd=C_NONE; ac_start(false); n=0; while ((ac_running()||g_ac_request) && n<1000){ ac_tick(nullptr); ++n; }
    CHECK(!ac_running() && g_cam_msg.find("geen")!=std::string::npos);
    g_cmd=C_NONE;
  }
  // ModLab-telemetrie: afgeleide waarden en Data Out-pakket
  {
    DoState st; DoFrame f; DoSample s;
    CHECK(!dataout_step(st, s, f));                       // zonder positie niets
    for (int i=0;i<=30;++i){ s=DoSample(); s.t=10+i/30.0; s.pos_ok=true; s.x=100; s.y=5; s.z=200+i*(20.0f/30); dataout_step(st,s,f); }
    CHECK(fabsf(f.speed-20)<0.5f && fabsf(f.yaw)<0.01f && fabsf(f.dist-20)<0.5f);  // 20 m/s naar +z
    s.t+=1/30.0; s.z+=5000; CHECK(dataout_step(st,s,f)); CHECK(f.speed==0 && fabsf(f.dist-20)<0.5f); // teleport: geen sprong
    s.t+=1/30.0; s.rpm_ok=true; s.rpm=6500; s.speed_ok=true; s.speed=33; dataout_step(st,s,f);
    CHECK(f.rpm==6500 && f.speed==33);
    uint8_t pk[DO_SIZE]; dataout_pack(f, pk);
    int32_t on; float rpm, pz, sp; memcpy(&on,pk,4); memcpy(&rpm,pk+16,4); memcpy(&pz,pk+252,4); memcpy(&sp,pk+256,4);
    CHECK(on==1 && rpm==6500 && pz==f.z && sp==33 && pk[323]=='M');
    CHECK(url_host("http://192.0.2.10:8443/x")=="192.0.2.10" && url_host("modlab.lan")=="modlab.lan");
    // audio-opname: WAV-header en stilte aanvullen
    uint8_t fmt[16]={1,0,2,0}; std::string h=wav_header(fmt,16,4000);
    uint32_t riff, fl, dl; memcpy(&riff,h.data()+4,4); memcpy(&fl,h.data()+16,4); memcpy(&dl,h.data()+40,4);
    CHECK(h.size()==44 && h.compare(0,4,"RIFF")==0 && h.compare(8,8,"WAVEfmt ")==0 && riff==36+4000 && fl==16 && dl==4000);
    CHECK(rec_gap_frames(1.0,48000,48000)==0 && rec_gap_frames(1.0,47000,48000)==0 && rec_gap_frames(2.0,48000,48000)==48000);
  }
  // kaart zonder positie van de auto: rond de camera, auto niet schrijven
  {
    g_entries.clear(); uintptr_t cm=(uintptr_t)B+0x1200; float cv[3]={555.5f, 300.f, -444.5f}; memcpy((void*)cm,cv,12);
    use_as_camera(cm); g_cmd=C_NONE;
    g_satcfg=SatCfg(); g_satcfg.settle=0;
    sat_start(nullptr,false,true);
    CHECK(g_sat.state==SAT_MOVE && g_sat.pos==0 && g_sat.cols==3 && g_sat.rows==3 && g_sat.cam_y==300.f);
    sat_tick(nullptr); float now[3]; memcpy(now,(void*)cm,12); CHECK(now[1]==300.f && now[0]==555.5f-150.f);
    g_sat.state=SAT_IDLE; g_entries.clear();
  }
  // drone-opname: nagebootste wereld (ruistextuur), toets ingedrukt = camera beweegt 3 px per beeld
  {
    static std::vector<uint8_t> W; g_test_world=&W; static const int WW=1200, WH=1200; static float camx=300, camy=600; static int held=-1;
    W.resize(WW*WH); unsigned r=12345; for (auto &v:W){ r=r*1103515245+12345; v=(uint8_t)(r>>16); }
    // wat vervagen zodat het volgen een glad landschap ziet
    for (int pass=0; pass<3; ++pass) for (int y=1;y<WH-1;++y) for (int x=1;x<WW-1;++x) W[y*WW+x]=(W[y*WW+x]*4+W[y*WW+x-1]+W[y*WW+x+1]+W[(y-1)*WW+x]+W[(y+1)*WW+x])/8;
    g_key_send=[](uint16_t sc, bool, bool down){ if(sc==0x39) return; if(!down){held=-1;return;} held = sc==0x11?0: sc==0x1F?1: sc==0x1E?2: sc==0x20?3:-1; };
    g_dr_grab=[](reshade::api::effect_runtime*, std::vector<unsigned char>&px, uint32_t&w, uint32_t&h){
      w=192; h=108; px.assign(w*h*4,255);
      for (uint32_t y=0;y<h;++y) for (uint32_t x=0;x<w;++x){ int wx=(int)camx+x, wy=(int)camy+y; uint8_t v=(wx>=0&&wy>=0&&wx<WW&&wy<WH)?W[wy*WW+wx]:0; unsigned char*p=&px[(y*w+x)*4]; p[0]=p[1]=p[2]=v; }
      return true; };
    g_dcfg=DroneCfg(); g_dcfg.rows=2; g_dcfg.cols=3; g_dcfg.settle=6; g_dcfg.every=1;
    dr_start(nullptr); CHECK(g_dr.st==DR_SETTLE);
    for (int f=0; f<4000 && g_dr.st!=DR_IDLE; ++f){
      dr_tick(nullptr);
      if (held==0) camy-=3; else if (held==1) camy+=3; else if (held==2) camx-=3; else if (held==3) camx+=3;
    }
    printf("  %s\n", g_dr_msg.c_str());
    CHECK(g_dr.st==DR_IDLE && g_dr.finished && g_dr.done==6 && g_dr.tiles.size()==6 && held==-1);
    // gemeten posities kloppen met de echte: tegel 0 op (0,0), rij 0 gaat omhoog (y negatief), rij 1 is naar rechts
    for (auto&t:g_dr.tiles) printf("  tegel r%d c%d: %.0f %.0f\n", t.r, t.c, t.px, t.py);
    CHECK(g_dr.tiles[0].px==0 && g_dr.tiles[0].py==0);
    CHECK(g_dr.tiles[2].py < -80 && fabsf(g_dr.tiles[2].px) < 10);
    CHECK(g_dr.tiles[3].px > 40);
    std::string ip; { std::wstring w=sat_dir()+L"\\dronemap.txt"; for(auto ch:w) ip+=(char)ch; } FILE*f=fopen(ip.c_str(),"r"); CHECK(f!=nullptr); if(f) fclose(f);
  }
  // stijgtoets zoeken: toets R (0x13) laat de camera stijgen = beeld zoomt uit
  {
    static float alt=1.0f; static int hk=-1;
    g_key_send=[](uint16_t sc, bool, bool down){ if(sc==0x39||sc==0x0E) return; hk = down ? sc : -1; };
    g_dr_grab=[](reshade::api::effect_runtime*, std::vector<unsigned char>&px, uint32_t&w, uint32_t&h){
      extern std::vector<uint8_t> *g_test_world;
      w=192; h=108; px.assign(w*h*4,255);
      for (uint32_t y=0;y<h;++y) for (uint32_t x=0;x<w;++x){
        int wx=600+(int)(((int)x-96)*alt), wy=600+(int)(((int)y-54)*alt);
        uint8_t v=(*g_test_world)[wy*1200+wx]; unsigned char*p=&px[(y*w+x)*4]; p[0]=p[1]=p[2]=v; }
      return true; };
    g_pad_status=[](){ return -1; }; // geen ViGEmBus: controller-kandidaat overslaan
    g_dcfg=DroneCfg(); dr_findup_start(nullptr); CHECK(g_dr.st==DR_FINDUP);
    for (int f=0; f<2000 && g_dr.st!=DR_IDLE; ++f){ dr_tick(nullptr); if (hk==0x13) alt*=1.02f; }
    printf("  %s\n", g_dr_msg.c_str());
    CHECK(g_dcfg.up_sc==0x13 && hk==-1);
  }
  // stijgen met het muiswiel: elke klik omhoog = iets hoger
  {
    static float alt2=1.0f;
    g_key_send=[](uint16_t sc, bool, bool down){ if(sc==0xF001 && down) alt2*=1.02f; };
    g_dr_grab=[](reshade::api::effect_runtime*, std::vector<unsigned char>&px, uint32_t&w, uint32_t&h){
      w=192; h=108; px.assign(w*h*4,255);
      for (uint32_t y=0;y<h;++y) for (uint32_t x=0;x<w;++x){
        int wx=600+(int)(((int)x-96)*alt2), wy=600+(int)(((int)y-54)*alt2);
        uint8_t v=(*g_test_world)[wy*1200+wx]; unsigned char*p=&px[(y*w+x)*4]; p[0]=p[1]=p[2]=v; }
      return true; };
    g_dcfg=DroneCfg(); dr_findup_start(nullptr);
    for (int f=0; f<4000 && g_dr.st!=DR_IDLE; ++f) dr_tick(nullptr);
    printf("  %s\n", g_dr_msg.c_str());
    CHECK(g_dcfg.up_sc==0xF001);
  }
  // virtuele controller: eerst een paar beelden "aansluiten", dan stijgt RT; zoeken vindt RT als eerste kandidaat
  {
    static float alt3=1.0f; static bool rt=false; static int calls=0;
    g_pad_status=[](){ return ++calls < 20 ? 0 : 1; };
    g_key_send=[](uint16_t sc, bool, bool down){ if(sc==0xF101) rt=down; };
    g_dr_grab=[](reshade::api::effect_runtime*, std::vector<unsigned char>&px, uint32_t&w, uint32_t&h){
      w=192; h=108; px.assign(w*h*4,255);
      for (uint32_t y=0;y<h;++y) for (uint32_t x=0;x<w;++x){
        int wx=600+(int)(((int)x-96)*alt3), wy=600+(int)(((int)y-54)*alt3);
        uint8_t v=(*g_test_world)[wy*1200+wx]; unsigned char*p=&px[(y*w+x)*4]; p[0]=p[1]=p[2]=v; }
      return true; };
    g_dcfg=DroneCfg(); dr_findup_start(nullptr);
    int f=0; for (; f<2000 && g_dr.st!=DR_IDLE; ++f){ dr_tick(nullptr); if (rt) alt3*=1.02f; }
    printf("  %s (%d beelden)\n", g_dr_msg.c_str(), f);
    CHECK(g_dcfg.up_sc==0xF101 && !rt && calls>=20);
    // opname: stijgen telt pas na het aansluiten, daarna los
    calls=0; float a0=alt3; g_dcfg.climb=30; g_dcfg.rows=1; g_dcfg.cols=1;
    dr_start(nullptr); CHECK(g_dr.st==DR_CLIMB && rt);
    for (int i=0;i<25;++i){ dr_tick(nullptr); if (rt) alt3*=1.01f; }
    CHECK(g_dr.st==DR_CLIMB); // nog bezig: 19 beelden wachten + 30 stijgen
    for (int i=0;i<40;++i){ dr_tick(nullptr); if (rt) alt3*=1.01f; }
    CHECK(g_dr.st!=DR_CLIMB && !rt && alt3>a0*1.2f);
    // zonder driver: opname stopt met een duidelijke melding
    g_pad_status=[](){ return -1; }; g_pad_state=-1;
    if (g_dr.st!=DR_IDLE) dr_stop(nullptr,"x","x");
    dr_start(nullptr); dr_tick(nullptr);
    CHECK(g_dr.st==DR_IDLE && g_dr_msg.find("ViGEmBus")!=std::string::npos);
    printf("  %s\n", g_dr_msg.c_str());
  }
  printf("ALLES OK\n"); return 0;
}
