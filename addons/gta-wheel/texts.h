// Every word on the screen, Dutch and English. UTF-8.
#pragma once
enum Text {
    T_TITLE, T_NO_WHEEL, T_SET_UP_FIRST, T_LOST, T_READY, T_WAIT, T_WHEEL, T_KEYS, T_BAD_ADDRESS,
    T_G_WHEEL, T_SET_UP, T_STEER, T_GAS, T_BRAKE, T_HAND, T_NOTHING_FOUND,
    T_G_GAME, T_HERE, T_ELSEWHERE, T_ADDRESS_HINT, T_EVERY, T_EVERY_HINT,
    T_P_READY, T_P_DRIVES, T_P_DRIVER, T_P_DENIED, T_P_FAILED,
    T_G_STEERING, T_WHEEL_DEGREES, T_GAME_DEGREES, T_DEAD,
    T_G_FORCE, T_FORCE_ON, T_STRENGTH, T_SHAKE, T_DAMPER, T_FORCE_OFF, T_FORCE_LATER, T_FORCE_GAME, T_FORCE_ASK, T_FORCE_BUSY, T_FORCE_GOOD, T_FORCE_STILL, T_FORCE_ROLLS, T_FORCE_NONE, T_FORCE_FAILED,
    T_LANGUAGE, T_NEXT, T_SKIP, T_CANCEL, T_FINISH,
    T_S_REST, T_S_STEER, T_S_GAS, T_S_BRAKE, T_S_HAND, T_S_UP, T_S_DOWN, T_S_SEEN, T_S_DONE,
    TEXTS
};
inline const char *const TEXT[TEXTS][2] = {
    {"ModLab Stuur", "ModLab Wheel"},
    {"Geen stuur gevonden. Steek het in deze pc.", "No wheel found. Plug it into this PC."},
    {"Stuur gevonden. Klik eerst op Instellen.", "Wheel found. Click Set up first."},
    {"Je stuur of pedalen zitten niet meer in deze pc.", "Your wheel or pedals are no longer plugged in."},
    {"Klaar. Draai aan het stuur of druk een pedaal in terwijl je in een auto zit.", "Ready. Turn the wheel or press a pedal while you are in a car."},
    {"Het spel antwoordt niet. Zit je in een auto, met het rijmodel van ModLab aan?", "The game does not answer. Are you in a car, with ModLab's driving model on?"},
    {"Je rijdt met het stuur.", "You drive with the wheel."},
    {"Het toetsenbord rijdt. Draai aan het stuur om over te nemen.", "The keyboard drives. Turn the wheel to take over."},
    {"Vul het IP-adres van de game-pc in: vier getallen met punten ertussen.", "Fill in the address of the game PC: four numbers with dots in between."},
    {"1. Stuur en pedalen", "1. Wheel and pedals"},
    {"Instellen...", "Set up..."},
    {"Stuur", "Wheel"}, {"Gas", "Gas"}, {"Rem", "Brake"}, {"Handrem", "Handbrake"},
    {"Nog geen stuur", "No wheel yet"},
    {"2. Welk spel?", "2. Which game?"},
    {"San Andreas, op deze pc", "San Andreas, on this PC"}, {"San Andreas, op de pc met dit adres:", "San Andreas, on the PC with this address:"},
    {"Kies in ModLab, op de pagina Stuur, dezelfde stand.", "Choose the same in ModLab, on the Steering wheel page."},
    {"Alle andere spellen: het stuur wordt een Xbox-controller", "All other games: the wheel becomes an Xbox controller"},
    {"Streamen met Moonlight? Kies dit voor je de stream start.", "Streaming with Moonlight? Choose this before you start the stream."},
    {"Klaar. Spellen zien een Xbox-controller. Draai aan het stuur of druk een pedaal in.", "Ready. Games see an Xbox controller. Turn the wheel or press a pedal."},
    {"Je rijdt met het stuur, als Xbox-controller.", "You drive with the wheel, as an Xbox controller."},
    {"De gratis driver ViGEmBus ontbreekt. De pagina Stuur in ModLab legt uit hoe je hem installeert.", "The free driver ViGEmBus is missing. The Steering wheel page in ModLab explains how to install it."},
    {"Dit programma mag geen controller maken. Lees \"All other games\" in README.txt.", "This program may not make a controller. Read \"All other games\" in README.txt."},
    {"De Xbox-controller kon niet gemaakt worden. Herstart deze pc en probeer opnieuw.", "The Xbox controller could not be made. Restart this PC and try again."},
    {"3. Sturen", "3. Steering"},
    {"Mijn stuur draait in totaal (graden)", "My wheel turns in total (degrees)"},
    {"Volle uitslag in het spel bij", "Full lock in the game at"},
    {"Dode zone van het spel", "Dead zone of the game"},
    {"4. Force feedback", "4. Force feedback"},
    {"Aan", "On"},
    {"Kracht", "Strength"}, {"Trillingen", "Shaking"}, {"Demping", "Damping"},
    {"Uit. Er gaat niets naar de motor van je stuur.", "Off. Nothing is sent to the motor of your wheel."},
    {"Komt later: force feedback wordt eerst nog op echte sturen getest.", "Comes later: force feedback is still being tested on real wheels."},
    {"Force feedback werkt alleen in San Andreas.", "Force feedback only works in San Andreas."},
    {"Zit je stuur stevig vast aan een bureau of rek? Een los stuur kan wegspringen en je hand bezeren.\n\nKlik op Ja en haal je handen weg. Het stuur draait zelf een klein stukje, zodat ModLab weet welke kant de motor op duwt.",
     "Is your wheel firmly clamped to a desk or a rig? A loose wheel can jump and hurt your hand.\n\nClick Yes and take your hands off. The wheel turns a little by itself, so that ModLab knows which way the motor pushes."},
    {"Even testen, handen weg...", "Testing, hands off..."},
    {"Aan. Je voelt de banden zodra je rijdt.", "On. You feel the tyres as soon as you drive."},
    {"Uit: het stuur bewoog niet. Zet Kracht wat hoger en probeer opnieuw.", "Off: the wheel did not move. Raise Strength a little and try again."},
    {"Uit: het stuur bleef vanzelf draaien. Zet het recht en probeer opnieuw.", "Off: the wheel went on turning by itself. Put it straight and try again."},
    {"Dit stuur heeft geen force feedback, of een ander programma gebruikt die.", "This wheel has no force feedback, or another program is using it."},
    {"Uit: het stuur weigerde de kracht. Sturen gaat gewoon door.", "Off: the wheel refused the force. Steering goes on."},
    {"English", "Nederlands"},
    {"Volgende", "Next"}, {"Overslaan", "Skip"}, {"Annuleren", "Cancel"}, {"Klaar", "Finish"},
    {"Zet het stuur recht. Trap het gas en de rem een keer in en laat alles weer los.\n\nKlik dan op Volgende.", "Put the wheel straight. Press the gas and the brake once and let everything go again.\n\nThen click Next."},
    {"Draai het stuur een kwartslag naar RECHTS.", "Turn the wheel a quarter turn to the RIGHT."},
    {"Laat het stuur los. Trap het GAS helemaal in.", "Let go of the wheel. Press the GAS all the way."},
    {"Trap de REM in, zo hard als je in het spel wilt remmen.", "Press the BRAKE, as hard as you want to brake in the game."},
    {"Druk op de knop voor de HANDREM, of klik op Overslaan.", "Press the button for the HANDBRAKE, or click Skip."},
    {"Druk op de knop of flipper om OP te schakelen, of klik op Overslaan.", "Press the button or paddle for a gear UP, or click Skip."},
    {"Druk op de knop of flipper om TERUG te schakelen, of klik op Overslaan.", "Press the button or paddle for a gear DOWN, or click Skip."},
    {"Gezien. Klik op Volgende.", "Got it. Click Next."},
    {"Alles is ingesteld.", "Everything is set up."},
};
// How it is going when the wheel is an Xbox controller. The wheel itself comes first, that part is the same for San Andreas.
template <class S> Text pad_text(const S &s) { return s.pad == pad::NO_DRIVER ? T_P_DRIVER : s.pad == pad::DENIED ? T_P_DENIED : s.pad == pad::FAILED ? T_P_FAILED : s.waiting ? T_P_READY : T_P_DRIVES; }
template <class S> Text state_text(const S &s, bool as_pad)
{
    return !s.any && s.wheel.empty() ? T_NO_WHEEL : !s.set_up ? T_SET_UP_FIRST : !s.plugged ? T_LOST : as_pad ? pad_text(s) : !s.address ? T_BAD_ADDRESS
         : s.answers ? (s.keys || s.waiting ? T_KEYS : T_WHEEL) : s.waiting ? T_READY : T_WAIT;
}
