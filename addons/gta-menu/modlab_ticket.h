// A card at the top of the screen for a few seconds: a fine, a visit of the police, a deal. For the police scripts of ModLab
// (addons/gta-mods), through modlab_ticket. A flash of a camera also lights up the screen. Reads and writes nothing in the game.
struct Ticket { int kind = 0, city = 0, amount = 0, a = 0, b = 0; DWORD at = 0; };
SRWLOCK g_ticket_lock = SRWLOCK_INIT;
Ticket g_ticket;
constexpr DWORD TICKET_MS = 6000, TICKET_FADE = 700;

constexpr int TICKET_KINDS = 26, TICKET_PRIVATE = 17;          // from here on it does not come from the police itself
std::string ticket_head(const Ticket &t)
{
    return std::string(CITY[t.city >= 0 && t.city < 3 ? t.city : 0]) + (t.kind < TICKET_PRIVATE ? tr(", politie", " Police Department") : "");
}
// Three lines: what happened, how much, what to do.
std::vector<std::string> ticket_lines(const Ticket &t)
{
    const std::string sum = money(t.amount), a = std::to_string(t.a), b = std::to_string(t.b);
    switch (t.kind)
    {
    case 1: return {tr("GEFLITST: door rood licht", "FLASHED: red light"), tr("Boete: ", "Fine: ") + sum + tr(", betalen in F2", ", pay in F2"), tr("Te laat betalen kost meer", "Paying late costs more")};
    case 2: return {tr("GEFLITST: ", "FLASHED: ") + a + tr(" km/u waar ", " km/h where ") + b + tr(" mag", " is allowed"),
                    tr("Boete: ", "Fine: ") + sum + tr(", betalen in F2", ", pay in F2"), tr("Te laat betalen kost meer", "Paying late costs more")};
    case 3: return {tr("Een agent zag je door rood rijden", "An officer saw you run a red light"), tr("Je valt op bij de politie", "The police noticed you"), ""};
    case 4: if (!t.amount)
            return {tr("Boete te laat: anderhalf keer zo duur", "Fine overdue: half as much again"), tr("Open: ", "Open: ") + money(t.a), tr("De politie komt bij je langs", "The police will pay you a visit")};
        return {tr("Boete te laat: anderhalf keer zo duur", "Fine overdue: half as much again"), tr("Afgehaald: ", "Collected: ") + sum, t.a > 0 ? tr("Nog open: ", "Still open: ") + money(t.a) : ""};
    case 5: return {tr("Boetes betaald", "Fines paid"), sum, ""};
    case 6: return {tr("Betalen lukt nu niet", "Paying is not possible now"), tr("Je hebt nodig: ", "You need: ") + sum, tr("en niet in een missie", "and not in a mission")};
    case 7: return {tr("Politie aan de deur", "Police at the door"), tr("Betaal ", "Pay ") + sum + tr(" in F2", " in F2"), tr("Je hebt ", "You have ") + a + tr(" minuten, anders komt er een wielklem", " minutes, or your car gets a clamp")};
    case 8: return {tr("Er zit een wielklem op je auto", "Your car has a wheel clamp"), tr("Betaal ", "Pay ") + sum + tr(" in F2", " in F2"), tr("Over ", "In ") + a + tr(" minuten wordt hij weggesleept", " minutes it is towed away")};
    case 9: return {tr("Je auto is weggesleept", "Your car was towed"), tr("Terugkopen kost ", "Buying it back costs ") + sum, tr("in de cirkel voor het politiebureau", "in the circle at the police station")};
    case 10: return {tr("Je auto terugkopen?", "Buy your car back?"), sum, tr("Blijf drie seconden in de cirkel staan", "Stay in the circle for three seconds")};
    case 11: return {tr("Je hebt je auto terug", "You have your car back"), tr("Betaald: ", "Paid: ") + sum, tr("Hij staat op straat voor het bureau", "It is in the street at the station")};
    case 12: return {tr("Achter slot en grendel", "Behind bars"), tr("Borg: ", "Bail: ") + sum, tr("Geen geld? Dan zit je je straf uit", "No money? Then you serve your time")};
    case 13: return {tr("Borg betaald", "Bail paid"), sum, tr("Je staat weer buiten", "You are outside again")};
    case 14: return {tr("Straf uitgezeten", "Time served"), "", std::to_string(t.a) + tr(" uur later sta je weer buiten", " hours later you are outside again")};
    case 17: return {tr("Een agent wil praten", "An officer wants to talk"), tr("Hij vraagt ", "He asks ") + sum, tr("Je boetes verdwijnen dan. F2, Politie", "Your fines will disappear. F2, Police")};
    case 18: return {tr("De agent is betaald", "The officer is paid"), sum, tr("Geen boetes meer, ", "No more fines, ") + std::to_string(t.a) + tr(" minuten lang", " minutes long")};
    case 19: return {tr("Boete verdwenen", "Fine disappeared"), sum, tr("De agent heeft het geregeld", "The officer took care of it")};
    case 20: return {tr("De agent wil zijn geld", "The officer wants his money"), sum, tr("Betaal binnen ", "Pay within ") + std::to_string(t.a) + tr(" minuten. F2, Politie", " minutes. F2, Police")};
    case 21: return {tr("De agent wordt gulzig", "The officer gets greedy"), tr("Hij wil nu ", "He now wants ") + sum, t.b ? tr("Is hij nog te vertrouwen? F2, Politie", "Can you still trust him? F2, Police") : tr("Betaal binnen ", "Pay within ") + std::to_string(t.a) + tr(" minuten. F2, Politie", " minutes. F2, Police")};
    case 22: return {tr("Verraden door de agent", "Betrayed by the officer"), t.amount ? tr("Boetes terug: ", "Fines back: ") + sum : std::string(tr("Ze weten waar je bent", "They know where you are")), tr("Maak dat je wegkomt", "Get out of there")};
    case 23: return {tr("De deal is voorbij", "The deal is over"), "", t.a ? tr("Hij klonk kwaad. Pas op", "He sounded angry. Watch out") : tr("Boetes blijven weer staan", "Fines stay again")};
    case 24: return {tr("Premiejagers", "Bounty hunters"), tr("Op je hoofd staat ", "On your head: ") + sum, t.a > 1 ? std::to_string(t.a) + tr(" man hebben je gevonden", " men have found you") : std::string(tr("Iemand heeft je gevonden", "Somebody has found you"))};
    case 25: return {tr("Premiejagers verslagen", "Bounty hunters beaten"), "", tr("Je naam gaat nog sneller rond", "Your name travels even faster now")};
    case 26: return {tr("De premie is opgehaald", "The reward is collected"), sum, tr("Even is het rustig", "It will be quiet for a while")};
    }
    return {};
}
#ifdef _WIN32
void draw_ticket()
{
    AcquireSRWLockShared(&g_ticket_lock);
    const Ticket t = g_ticket;
    ReleaseSRWLockShared(&g_ticket_lock);
    const DWORD age = GetTickCount() - t.at;
    if (!t.kind || age >= TICKET_MS)
        return;
    const ImVec2 all = ImGui::GetIO().DisplaySize;
    if (all.x < 100 || all.y < 100)
        return;
    auto *l = ImGui::GetForegroundDrawList();
    ImFont *f = ImGui::GetFont();
    if ((t.kind == 1 || t.kind == 2) && age < 260)            // short, and not quite white
        l->AddRectFilled(ImVec2(0, 0), all, (unsigned)(150 * (260 - age) / 260) << 24 | 0xffffff);
    const float in = std::min(1.f, age / 180.f), out = age > TICKET_MS - TICKET_FADE ? (TICKET_MS - age) / (float)TICKET_FADE : 1.f;
    const unsigned al = (unsigned)(255 * in * out), COLOUR[] = {0x4a3a20, 0x2a5a8c, 0x7a3a5a};      // BGR: dark blue, orange-brown, purple
    const float u = all.y / 1080.f, k = 1.f / std::max(1.f, ImGui::GetFontSize());
    std::vector<std::string> s = ticket_lines(t);
    s.insert(s.begin(), ticket_head(t));
    const float size[] = {17 * u, 25 * u, 21 * u, 17 * u};
    float w = 0;
    for (size_t i = 0; i < s.size(); ++i)
        w = std::max(w, ImGui::CalcTextSize(s[i].c_str()).x * size[i] * k);
    w += 48 * u;
    const float x = (all.x - w) / 2, y = 70 * u - 20 * u * (1 - in), head = 30 * u, h = head + (s.back().empty() ? 78 : 104) * u;
    l->AddRectFilled(ImVec2(x, y), ImVec2(x + w, y + h), (al * 225 / 255) << 24 | 0x1c1814, 6 * u);
    l->AddRectFilled(ImVec2(x, y), ImVec2(x + w, y + head), al << 24 | COLOUR[t.city >= 0 && t.city < 3 ? t.city : 0], 6 * u);
    float at = y + 6 * u;
    for (size_t i = 0; i < s.size(); ++i)
    {
        l->AddText(f, size[i], ImVec2(x + 24 * u, at), al << 24 | (i == 2 ? 0x5ac8ff : i == 3 ? 0xb4b4b4 : 0xffffff), s[i].c_str());
        at += i == 0 ? head + 4 * u : size[i] + 8 * u;
    }
}
#else
void draw_ticket() {}
#endif
