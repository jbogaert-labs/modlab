// ModLab GTA audio probe (read-only). Install as CLEO/modlab-audio-probe[mem][dll].js next to
// modlab_audio_probe.dll in Gameface/Binaries/Win64 of San Andreas DE. Once the game runs, it calls the DLL once:
// the DLL looks up the vehicle audio settings table and writes modlab-audio-probe.txt next to itself. Nothing in the
// game is changed. Remove both files afterwards.
const dir = typeof __dirname !== "undefined" ? __dirname : "";
let lib = null;
for (const p of [dir + "\\modlab_audio_probe.dll", dir + "\\..\\modlab_audio_probe.dll", "modlab_audio_probe.dll"]) {
  try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
  if (lib) break;
}
if (!lib) {
  log("ModLab audio probe: modlab_audio_probe.dll not found");
} else {
  wait(3000);
  const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
  const hits = Memory.Fn.X64I32(get("modlab_audio_probe"))();
  log("ModLab audio probe: " + hits + " table(s) found, see modlab-audio-probe.txt");
  showTextBox("ModLab audio probe: " + hits + " table(s) found");
}
