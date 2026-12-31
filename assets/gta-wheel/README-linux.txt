ModLab Wheel
============

ENGLISH
1. Unzip this folder on the PC that your steering wheel is plugged into.
2. Open a terminal in the folder and start ./modlab-wheel. Nothing is installed.
3. Choose San Andreas or all other games. Follow the steps: turn right, gas, brake, handbrake. Then it asks where the game runs: on another PC, type the
   address of that PC. In ModLab, on the page "Steering wheel", fill in the address of the PC with the wheel.
4. Get into a car and turn the wheel. The keyboard keeps working.
All other games: ./modlab-wheel --xbox
   The wheel becomes an Xbox controller. Start it before the game, or before the stream with Moonlight: Moonlight passes the
   controller on. Gas and brake are the triggers, the handbrake is A, gear up is B and gear down is X.
   Nothing around the middle? Set the dead zone of the game to 0, or start with --dead 20. San Andreas again: --gta
   "May not make a controller"? The program shows two lines to type. They give the user at this screen access to /dev/uinput.
Again: ./modlab-wheel --setup      Everything else: ./modlab-wheel --help

NEDERLANDS
1. Pak deze map uit op de pc waar je stuur in zit.
2. Open een terminal in de map en start ./modlab-wheel. Er wordt niets geinstalleerd.
3. Kies San Andreas of alle andere spellen. Volg de stappen: naar rechts draaien, gas, rem, handrem. Daarna vraagt het waar het spel draait: op een andere pc,
   typ dan het adres van die pc. Vul in ModLab, op de pagina "Stuur", het adres in van de pc met het stuur.
4. Stap in een auto en draai aan het stuur. Het toetsenbord blijft werken.
Alle andere spellen: ./modlab-wheel --xbox
   Het stuur wordt een Xbox-controller. Start dit voor het spel, of voor de stream met Moonlight: Moonlight geeft de controller
   door. Gas en rem zijn de triggers, de handrem is A, opschakelen is B en terugschakelen is X.
   Niets rond het midden? Zet de dode zone in het spel op 0, of start met --dead 20. Weer San Andreas: --gta
   "Mag geen controller maken"? Het programma toont twee regels om te typen. Die geven wie aan dit scherm zit toegang tot
   /dev/uinput.
Opnieuw: ./modlab-wheel --setup      Al het andere: ./modlab-wheel --help

Network (San Andreas only): UDP port 47790, only between these two PCs. Settings: ~/.config/modlab/wheel.ini
