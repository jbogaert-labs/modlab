# Bijwerken

*[English](updating.md) · Nederlands*

Draai hetzelfde installatiecommando opnieuw. Je `.env` en de map `data` worden nooit overschreven.

- Linux: `curl -fsSL https://docs.jbogaert.be/modlab/install.sh | bash`
- Windows: `irm https://docs.jbogaert.be/modlab/install.ps1 | iex`

Met de hand, in de installatiemap (`/opt/modlab` of `%USERPROFILE%\modlab`):

```bash
docker compose pull
docker compose up -d
```

## Met één klik (Beheer)

De startpagina linkt naar **Beheer** (`/admin.html`): huidige en nieuwste versie, de changelog van elke nieuwere
release en een knop **Bijwerken** met een live log. De knop werkt alleen als ModLab het image van GitHub draait en de
Docker-socket heeft:

```bash
curl -fsSLO https://raw.githubusercontent.com/jbogaert-labs/modlab/main/compose.update.yaml
echo 'COMPOSE_FILE=compose.yaml:compose.update.yaml' >> .env
docker compose up -d
```

ModLab start dan een kleine helper-container uit zijn eigen image die het nieuwe image ophaalt, de ModLab-container
met dezelfde instellingen opnieuw maakt en de vorige versie weer start als de nieuwe niet blijft draaien. De
Docker-socket geeft root op de host: doe dit alleen op een machine die je vertrouwt. Zonder socket (of bij een image
dat je zelf bouwt) toont de pagina de exacte commando's.

Vóór het ophalen vraagt de helper aan GitHub of de release-workflow van ModLab precies dat image bouwde. Zo niet, of is
GitHub niet bereikbaar, dan verandert er niets en staat de reden in het log.

De nieuwe container krijgt de rechten van de huidige `compose.yaml`; poorten, volumes, netwerken en je eigen variabelen
blijven. De knop past de `compose.yaml` in je installatiemap niet aan: voer daarvoor het installatiecommando uit.

**Gebruik je ClusterForge?** Werk ModLab bij in ClusterForge, nooit met deze knop: een container die zichzelf
vervangt, haalt hem onder ClusterForge vandaan en kan de cluster beschadigen. Zet `MODLAB_INSTALL=clusterforge` (of
een label met `clusterforge`) en de knop blijft uit.

Op één versie blijven: zet `MODLAB_TAG=1.0.0` in `.env` (standaard `latest`). Vanaf de release na 1.23.0 werkt `v1.24.0` even goed als `1.24.0`.

Vanuit een git-checkout (bouwen uit broncode):

```bash
git pull
MODLAB_VERSION=$(git describe --always --dirty) docker compose up -d --build
```

De versie staat rechtsboven op elke pagina en onder *Beheer → Over & updates* op de startpagina. Wat er veranderd is:
zie de [releases](https://github.com/jbogaert-labs/modlab/releases).
