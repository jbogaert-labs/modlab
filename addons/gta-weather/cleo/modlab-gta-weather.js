// ModLab weather (GTA Trilogy DE): loads modlab_gta_weather.addon64. The standard version of ReShade skips add-ons that it
// finds next to it, but works with one that is already in the game. ModLab installs this script as
// CLEO/modlab-gta-weather[mem][dll].js; the [mem] and [dll] tokens give CLEO Redux permission to load the add-on.
// With the version of ReShade that has full add-on support the add-on is loaded already, and this changes nothing.
const NAME = "modlab_gta_weather.addon64";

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
log("ModLab weather: " + (lib ? "add-on loaded" : NAME + " not found or refused, the weather of the game stays"));
while (lib) wait(60000);      // a script that ends could take the add-on with it
