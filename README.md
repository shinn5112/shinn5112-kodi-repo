# shinn5112 Kodi Repository

A Kodi add-on repository, generated and published automatically by GitHub Actions. Requires Kodi 20 (Nexus) or newer.

## Add-ons

### HDMI CEC Power Controls (`script.module.hdmi-cec-power-controls`)

Source: [shinn5112/kodi-hdmi-cec-power-controls](https://github.com/shinn5112/kodi-hdmi-cec-power-controls)

Lets you turn a TV on or off over HDMI CEC by calling the add-on through Kodi's JSON-RPC API.

## Install

1. Download [repository.shinn5112-1.0.1.zip](https://raw.githubusercontent.com/shinn5112/shinn5112-kodi-repo/main/repository.shinn5112/repository.shinn5112-1.0.1.zip).
2. In Kodi: **Add-ons -> Install from zip file** and select the zip (enable installs from unknown sources if prompted).
3. **Add-ons -> Install from repository -> shinn5112 Kodi Repository**, then pick an add-on.

## How it works

- [build-repository.yml](.github/workflows/build-repository.yml) rebuilds the calling source on an `addon-release` dispatch and preserves all other catalog entries. Manual runs rebuild all sources by default, or only the specified GitHub repositories, then commit changes to `main`.
- Add-on repositories send the dispatch when they publish a stable release. They need a `KODI_REPO_TOKEN` secret: a fine-grained personal access token with **Contents: read and write** on this repository.
- A dispatch must include `client_payload.repository` as `owner/repo`, matching a configured GitHub source. The optional `tag` is recorded in the commit message; the configured branch or tag is what gets built.
- `scripts/create_repository.py` also copies each add-on's icon, fanart and screenshots (as declared in its `<assets>`) next to the generated zip so Kodi can show them.
- `repository.shinn5112` is built from [src/repository.shinn5112](src/repository.shinn5112).
- The root `addons.xml`, its checksum and the add-on directories are generated output. Do not edit them by hand.

## Configuration

The add-ons to publish come from the `ADDON_SOURCES` Actions variable (Settings -> Secrets and variables -> Actions -> Variables), one per line:

```
https://github.com/shinn5112/kodi-hdmi-cec-power-controls.git#main
```

Each entry is `REPOSITORY_URL#BRANCH_OR_TAG:PATH`, where the branch and path are optional. If the variable is unset, the add-on above is used. Setting it replaces that list, so include every add-on you want published.

To publish other Kodi repository add-ons for users to install separately, set the optional `REPOSITORY_SOURCES` Actions variable to their Git URLs, one per line, in the same format. Each source must contain an `addon.xml` with an `xbmc.addon.repository` extension. These sources are added alongside `ADDON_SOURCES`; they do not replace it or import the other repositories' add-ons. Kodi uses the URLs in each installed repository add-on to retrieve its catalog and updates.

For a selective manual run, enter one or more GitHub `owner/repo` names in the **repositories** input, separated by commas or whitespace. Every configured add-on or repository source from those GitHub repositories is rebuilt; unknown names fail the run. Leave the input empty to rebuild all configured sources, including `repository.shinn5112`. Selective builds require an existing `addons.xml` and preserve its other entries, so use a full build to remove sources from the catalog or to rebuild `repository.shinn5112`.

Add-on zips are built with `git archive`, so an add-on repository can keep development-only files out of its zip with `export-ignore` rules in a `.gitattributes` file.

## Adding an add-on

1. Add its Git URL to `ADDON_SOURCES`.
2. Optionally add a workflow to that repository that sends an `addon-release` `repository_dispatch` to this one on release (see the notify workflows in the existing add-ons).
3. Run **Build Kodi repository** from the Actions tab.

More detail is in [docs/steering](docs/steering).

## Adding a Kodi repository

1. Add the Git URL and, if needed, the path to its repository add-on to `REPOSITORY_SOURCES`.
2. Run **Build Kodi repository** from the Actions tab. Users can then install that repository add-on from this repository.
