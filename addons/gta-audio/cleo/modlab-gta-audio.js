// ModLab GTA audio: own engine sound per car (San Andreas DE). ModLab installs this script as
// CLEO/modlab-gta-audio[mem][dll].js with modlab_gta_audio.dll and modlab-gta-audio.txt next to it. When the game starts
// it calls the DLL once: the cars listed in the text file get their own engine bank (see
// addons/gta-audio/modlab_gta_audio.cpp). The [mem] and [dll] tokens give CLEO Redux permission to load the DLL.
const dir = typeof __dirname !== "undefined" ? __dirname : "";
let lib = null;
for (const p of [dir + "\\modlab_gta_audio.dll", "modlab_gta_audio.dll"]) {
  try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
  if (lib) break;
}
if (!lib) {
  log("ModLab audio: modlab_gta_audio.dll not found");
} else {
  const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
  const n = Memory.Fn.X64I32(get("modlab_audio_apply"))();
  log(n >= 0 ? "ModLab audio: own engine sound for " + n + " car(s)" : "ModLab audio: nothing changed (" + n + "), see modlab-gta-audio.log");
}
