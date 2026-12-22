# Updating

*English · [Nederlands](updating.nl.md)*

Run the same install command again. Your `.env` and `data` folder are never overwritten.

- Linux: `curl -fsSL https://docs.jbogaert.be/modlab/install.sh | bash`
- Windows: `irm https://docs.jbogaert.be/modlab/install.ps1 | iex`

By hand, in the install folder (`/opt/modlab` or `%USERPROFILE%\modlab`):

```bash
docker compose pull
docker compose up -d
```

## With one click (Admin)

The start page links to **Admin** (`/admin.html`): current and latest version, the changelog of every newer release,
and an **Update** button with a live log. The button only works when ModLab runs the image from GitHub and has the
Docker socket:

```bash
curl -fsSLO https://raw.githubusercontent.com/jbogaert-labs/modlab/main/compose.update.yaml
echo 'COMPOSE_FILE=compose.yaml:compose.update.yaml' >> .env
docker compose up -d
```

ModLab then starts a small helper container from its own image that pulls the new image, recreates the ModLab
container with the same settings and starts the previous version again if the new one does not keep running. The
Docker socket gives root on the host: only do this on a machine you trust. Without the socket (or for an image you
built yourself) the page shows the exact commands instead.

Before it pulls, the helper asks GitHub whether the release workflow of ModLab built exactly that image. If not, or if
GitHub cannot be reached, nothing changes and the log says why.

The new container gets the permissions of the current `compose.yaml`; ports, volumes, networks and your own variables
stay. The button does not change the `compose.yaml` in your install folder: run the install command for that.

**Using ClusterForge?** Update ModLab in ClusterForge, never with this button: a container that replaces itself
pulls it out from under ClusterForge and can damage the cluster. Set `MODLAB_INSTALL=clusterforge` (or a label with
`clusterforge`) and the button stays off.

Stay on one version: set `MODLAB_TAG=1.0.0` in `.env` (default `latest`). From the release after 1.23.0 on, `v1.24.0` works as well as `1.24.0`.

From a git checkout (building from source):

```bash
git pull
MODLAB_VERSION=$(git describe --always --dirty) docker compose up -d --build
```

The version is shown at the top right of every page and under *Admin → About & updates* on the start page.
What changed: see the [releases](https://github.com/jbogaert-labs/modlab/releases).
