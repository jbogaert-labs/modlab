// Offline renderer: render <folder with scene.txt> <route.csv> <out.f32>
// route.csv, no header: t (s), x, y, z, hour, city, water, water_distance, water_pan, rain, speed, indoors, in_car, strike (0 or 0..1)
// Values between two lines are interpolated. Writes stereo 32-bit float at 48 kHz.
#include "../ogg.h"
#include <cstdio>
#include <fstream>
#include <iterator>

static std::vector<uint8_t> slurp(const std::string &p) { std::ifstream f(p, std::ios::binary); return {std::istreambuf_iterator<char>(f), {}}; }

int main(int argc, char **argv)
{
    if (argc != 4) { fprintf(stderr, "usage: render folder route.csv out.f32\n"); return 2; }
    std::string dir = std::string(argv[1]) + "/", err;
    auto t = slurp(dir + "scene.txt");
    std::vector<amb::Layer> layers;
    if (!amb::parse_scene(std::string(t.begin(), t.end()), layers, err)) { fprintf(stderr, "%s\n", err.c_str()); return 1; }
    for (auto &l : layers) for (auto &f : l.files) {
        auto s = amb::read_ogg(slurp(dir + f), err);
        if (!s) { fprintf(stderr, "%s: %s\n", f.c_str(), err.c_str()); return 1; }
        l.sounds.push_back(s);
    }
    struct Row { float v[14]; };
    std::vector<Row> r;
    FILE *d = fopen(argv[2], "r"), *o = fopen(argv[3], "wb");
    if (!d || !o) { fprintf(stderr, "cannot open files\n"); return 1; }
    for (Row w;;) {
        int n = 0;
        while (n < 14 && fscanf(d, n ? ",%f" : "%f", &w.v[n]) == 1) ++n;
        if (n < 14) break;
        r.push_back(w);
    }
    if (r.size() < 2) { fprintf(stderr, "empty route\n"); return 1; }
    amb::Mixer m(std::move(layers), 11);
    std::vector<float> buf(960);
    size_t k = 0;
    for (float at = r[0].v[0]; at < r.back().v[0]; at += .01f) {
        while (k + 2 < r.size() && r[k + 1].v[0] <= at) { ++k; if (r[k].v[13] > 0) m.strike(r[k].v[13]); }
        float u = amb::clamp01((at - r[k].v[0]) / std::max(.001f, r[k + 1].v[0] - r[k].v[0])), v[13];
        for (int i = 0; i < 13; ++i) v[i] = r[k].v[i] + (r[k + 1].v[i] - r[k].v[i]) * u;
        amb::Input in{v[1], v[2], v[3], std::fmod(v[4], 24.f), v[5], v[6], v[7], v[8], v[9], v[10], r[k].v[11] != 0, r[k].v[12] != 0};
        m.render(in, true, buf.data(), 480);
        fwrite(buf.data(), 4, buf.size(), o);
    }
    fclose(o); fclose(d);
}
