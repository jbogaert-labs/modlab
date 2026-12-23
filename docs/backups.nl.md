# Back-ups

*[English](backups.md) · Nederlands*

**Maak een back-up van je mods en saves voor je begint.** Veel plugins zijn nog *Experimenteel*.

- **Automatische back-ups**: elke ModLab-tool maakt een back-up op de game-pc voordat hij een gamebestand schrijft, en
  weigert te schrijven zolang de game draait. Elke tool kan zijn eigen wijzigingen terugzetten.
- **Back-up alles** (Forza Horizon 6 → *FH6 Back-up alles*): een volledige kopie van het motorgeluid (EngineSynth,
  ModularCars) en `zipmanifest`, met een sha256-manifest, op de game-pc naast de gamemap in `ModLab-backups/`. **Herstellen** maakt eerst een back-up van
  de huidige staat en zet daarna alleen de gewijzigde bestanden terug.
- **Crashlog**: toont crashes van de game met foutcode en module, gekoppeld aan wat ModLab vlak ervoor veranderde, en
  zet alles sinds een gekozen tijdstip in één keer terug (eerst een proefrun).
- **Saves**: ModLab raakt je saves niet aan, maar kopieer je save-map zelf voor je experimentele plugins probeert.
- **ModLab's eigen data** staat in de map `data` naast `compose.yaml`: zie hieronder.

![De pagina Back-up alles met drie back-ups](assets/screenshots/backup.png)

## ModLab's eigen data

Instellingen, de login, projecten, motorgeluid-banken en de database staan in `data`. Maak een back-up terwijl ModLab
draait, in de map met `compose.yaml`:

```bash
docker compose exec -u app modlab python -m plugins.data_backup create
```

Het bestand komt in `data/own-backups`. `data/uploads` en `data/jobs` (opnames en builds) zitten er niet in, omdat die heel
groot kunnen zijn; met `--full` wel. **Kopieer het bestand en `.env` naar een andere machine**: in `.env` staat de sleutel
voor opgeslagen wachtwoorden en die zit niet in de back-up. Het bestand bevat je login en sleutels, dus houd het privé.
ModLab wist deze back-ups nooit zelf.

**Terugzetten:**

```bash
docker compose stop modlab
docker compose run --rm modlab python -m plugins.data_backup restore /data/own-backups/<bestand>
docker compose up -d
```

De back-up wordt eerst volledig gecontroleerd. Wat er stond, verhuist naar `data/before-restore-<tijd>`; wis die map als
alles werkt. Een back-up zonder `--full` laat `uploads` en `jobs` zoals ze zijn; builds van na de
back-up blijven in de lijsten staan.

De map zelf kopiëren kan ook: stop ModLab eerst en kopieer of herstel altijd **de hele map**. Zet nooit alleen `modlab.db`
terug: een nieuwere `modlab.db-wal` naast een oudere `modlab.db` beschadigt de database.

**"The database is damaged"** in het log: ModLab start dan niet en verandert niets. Zet een back-up terug zoals hierboven.
Geen back-up? ModLab kopieert de database voordat een update de tabellen wijzigt, naar `data/database-copies`. Zet met
ModLab gestopt `modlab.db`, `modlab.db-wal` en `modlab.db-shm` opzij, kopieer het nieuwste bestand uit die map naar
`data/modlab.db` en start opnieuw.
