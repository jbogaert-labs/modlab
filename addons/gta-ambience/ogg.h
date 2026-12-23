// Reads an Ogg Vorbis file into memory as 16-bit sound at 48 kHz.
#pragma once
#include "ambience_core.h"
#define STB_VORBIS_NO_STDIO
#define STB_VORBIS_NO_PUSHDATA_API
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wall"
#pragma GCC diagnostic ignored "-Wextra"
#include "third_party/stb_vorbis.c"
#undef L          // short names of stb_vorbis
#undef C
#undef R
#undef CHECK
#pragma GCC diagnostic pop

namespace amb {
inline SoundPtr read_ogg(const std::vector<uint8_t> &b, std::string &err)
{
    int e = 0;
    std::unique_ptr<stb_vorbis, void (*)(stb_vorbis *)> v(b.empty() ? nullptr : stb_vorbis_open_memory(b.data(), (int)b.size(), &e, nullptr), stb_vorbis_close);
    if (!v) { err = "no Ogg Vorbis file"; return nullptr; }
    auto info = stb_vorbis_get_info(v.get());
    unsigned frames = stb_vorbis_stream_length_in_samples(v.get());
    if (info.sample_rate != RATE || info.channels < 1 || info.channels > 2) { err = "must be mono or stereo at 48 kHz"; return nullptr; }
    if (frames < 2 || frames > 180u * RATE) { err = "must last at most three minutes"; return nullptr; }
    auto s = std::make_shared<Sound>();
    s->channels = info.channels;
    s->pcm.resize((size_t)frames * info.channels);
    size_t at = 0;
    while (at < s->pcm.size()) {
        int n = stb_vorbis_get_samples_short_interleaved(v.get(), info.channels, s->pcm.data() + at, (int)(s->pcm.size() - at));
        if (n <= 0) break;
        at += (size_t)n * info.channels;
    }
    s->pcm.resize(at);
    if (s->frames() < 2) { err = "holds no sound"; return nullptr; }
    return s;
}
}  // namespace amb
