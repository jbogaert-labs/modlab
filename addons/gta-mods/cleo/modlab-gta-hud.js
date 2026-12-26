// ModLab GTA clean screen: Shift+H hides the HUD and the radar for photos, and shows them again. San Andreas DE only.
// Nothing is saved: after a restart of the game everything is visible as usual.
const KEY_H = 0x48, KEY_SHIFT = 0x10;

function makeScreen(native, note) {
  let hidden = false;
  const show = (on) => { native("DISPLAY_HUD", on); native("DISPLAY_RADAR", on); };
  return {
    toggle() { hidden = !hidden; show(!hidden); note(hidden ? "hidden" : "visible"); },
    keep() { if (hidden) show(false); },     // the game or a mission can switch them on again
  };
}

function pressedKey() {
  const lib = DynamicLibrary.Load("user32.dll");
  const f = Memory.Fn.X64I32((lib.getProcedure || lib.GetProcedure).call(lib, "GetAsyncKeyState"));
  return (key) => (f(key) & 0x8000) !== 0;
}

function main() {
  const note = (s) => log("ModLab hud: " + s), screen = makeScreen(native, note), pressed = pressedKey();
  let was = true;
  note("ready");
  while (true) {
    wait(0);
    const down = pressed(KEY_H), hit = down && !was;
    was = down;
    if (hit && pressed(KEY_SHIFT)) screen.toggle(); else screen.keep();
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { makeScreen };
else main();
