"""Safe input options for ffmpeg/ffprobe.

ModLab feeds ffmpeg files it did not create itself: uploads, YouTube/Freesound downloads, sounds from game banks.
ffmpeg picks the demuxer from the file *content*, so a file that is really an HLS playlist (.m3u8) or an ffconcat
list makes ffmpeg open the URLs or local paths listed inside it: a server-side request (SSRF) to any host the server
can reach, or reading files outside the data folder.

INPUT goes right before every '-i':
- protocol_whitelist file,pipe,fd (fd = stdin given as "-"): no http/https/tcp/udp/rtmp/... from inside a media file.
- format_whitelist: only plain audio/video containers (and the raw PCM formats ModLab pipes in itself). Playlist and
  list demuxers (hls, concat, dash, image2 sequences, ...) are not on the list, so they are refused outright.
"""

FORMATS = ",".join((
    # audio containers
    "wav", "w64", "rf64", "aiff", "caf", "au", "flac", "mp3", "ogg", "aac", "wv", "ape", "amr", "xwma",
    # video containers (audio track of a downloaded video)
    "mov", "mp4", "m4a", "3gp", "3g2", "mj2", "matroska", "webm", "asf", "avi", "mpeg", "flv",
    # raw PCM that ModLab writes to ffmpeg's stdin itself
    "s16le", "f32le",
))
INPUT = ["-protocol_whitelist", "file,pipe,fd", "-format_whitelist", FORMATS]
