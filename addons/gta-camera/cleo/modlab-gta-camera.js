// ModLab camera (San Andreas DE): loads modlab_gta_camera.addon64. The standard version of ReShade skips add-ons that it
// finds next to it, but works with one that is already in the game. ModLab installs this script as
// CLEO/modlab-gta-camera[mem][dll].js; the [mem] and [dll] tokens give CLEO Redux permission to load the add-on.
// With the version of ReShade that has full add-on support the add-on is loaded already, and this changes nothing.
const NAME = "modlab_gta_camera.addon64";

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + NAME, NAME]) {
    try {
      const lib = DynamicLibrary.Load(p);
      if (lib) return lib;
    } catch (e) { /* the next path */ }
  }
  return null;
}

const lib = load();
log("ModLab camera: " + (lib ? "add-on loaded" : NAME + " not found or refused, the colours of the game stay"));
while (lib) wait(60000);      // a script that ends could take the add-on with it
