// Offline renderer: render <pack.mle> <drive.csv> <out.f32> [trace.csv [tyres.pcm]]
// drive.csv: t,in_car,speed (m/s),throttle,brake,health,distance,pan,interior[,speed sideways]; one line per game frame, no header.
// Writes stereo 32-bit float at 48 kHz; the trace holds time, speed, engine speed, gear, load and slip.
#include "../tyres.h"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>

int main(int argc, char **argv)
{
    if (argc < 4) { fprintf(stderr, "usage: render pack.mle drive.csv out.f32 [trace.csv [tyres.pcm]]\n"); return 2; }
    std::ifstream f(argv[1], std::ios::binary);
    std::vector<uint8_t> b((std::istreambuf_iterator<char>(f)), {});
    mle::Pack pack; std::string err;
    if (!mle::read_pack(b, pack, err)) { fprintf(stderr, "%s\n", err.c_str()); return 1; }
    FILE *d = fopen(argv[2], "r"), *o = fopen(argv[3], "wb"), *t = argc > 4 ? fopen(argv[4], "w") : nullptr;
    if (!d || !o) { fprintf(stderr, "cannot open files\n"); return 1; }
    mle::Voicing how{pack.cfg};         // PITCH, DARK, DEEP and LOW: as in modlab-engine-cars.txt
    if (const char *e = getenv("PITCH")) how.pitch = (float)atof(e);
    if (const char *e = getenv("DARK")) how.dark = (float)atof(e);
    if (const char *e = getenv("DEEP")) how.deep = (float)atof(e);
    if (const char *e = getenv("LOW")) how.low = (float)atof(e);
    if (!mle::sane(how)) { fprintf(stderr, "settings out of range\n"); return 1; }
    std::vector<int16_t> bangs;
    if (const char *e = getenv("BANGS")) {
        std::ifstream r(e, std::ios::binary); std::vector<uint8_t> q((std::istreambuf_iterator<char>(r)), {});
        if (q.size() != (size_t)mle::PopBank::COUNT * mle::PopBank::LEN * 2) { fprintf(stderr, "pops: wrong size\n"); return 1; }
        bangs.resize(q.size() / 2); std::memcpy(bangs.data(), q.data(), q.size()); mle::pop_bank.x = bangs.data(); how.bangs = true;
    }
    if (const char *e = getenv("POPS")) how.cfg.pops = (float)atof(e);
    mle::Synth syn(pack, how);
    mle::Input in;
    std::vector<uint8_t> raw;
    if (argc > 5) { std::ifstream r(argv[5], std::ios::binary); raw.assign(std::istreambuf_iterator<char>(r), {}); }
    std::vector<int16_t> pcm(raw.size() / 2);
    std::memcpy(pcm.data(), raw.data(), pcm.size() * 2);
    mle::Tyres tyres(pcm.data(), (int)pcm.size());
    float slide = 0;
    char line[256];
    std::vector<float> buf;
    double at = 0, tm; int car, inside;
    while (fgets(line, sizeof line, d) && sscanf(line, "%lf,%d,%f,%f,%f,%f,%f,%f,%d,%f", &tm, &car, &in.speed, &in.throttle, &in.brake, &in.health, &in.distance, &in.pan, &inside, &slide) >= 9) {
        in.in_car = car; in.interior = inside;
        int n = (int)((tm - at) * mle::RATE);
        if (n <= 0) continue;
        at += (double)n / mle::RATE;
        buf.assign((size_t)n * 2, 0);
        syn.render(in, buf.data(), n);
        if (!pcm.empty()) tyres.render(in, slide, buf.data(), n);
        fwrite(buf.data(), 4, buf.size(), o);
        if (t) fprintf(t, "%.4f,%.2f,%.0f,%d,%.3f,%.3f,%d\n", at, in.speed, syn.drive.rpm, syn.drive.gear, syn.drive.load, tyres.amount(), syn.flames());
    }
    fclose(o); if (t) fclose(t);
    printf("peak %.3f\n", syn.peak());
}
