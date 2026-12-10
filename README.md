# shunsui18 Arch repository

Packages Aurora and Hayase for x86_64 without modifying their upstream AppImages. Custom icons and desktop files are tracked in Git; generated packages and databases belong in Releases. The workflow checks hourly and can also run manually. It rebuilds both packages when either changes, increasing pkgrel for unchanged versions to avoid replacing existing package filenames.

## Build locally (Arch, non-root)

```bash
sudo pacman -Syu --needed base-devel python python-yaml curl libarchive zstd xz gzip bzip2 fuse2
python scripts/build.py
sudo pacman -U dist/*.pkg.tar.zst
```

The builder requires SHA-256/SHA-512 metadata from upstream, checks ELF architecture and AppImage magic, and never runs downloaded AppImages during packaging. The generated PKGBUILDs are saved under dist. Missing checksums or unsupported archive layouts stop the build. Use a fresh dist directory for each local build.

## Publish source repository

Install GitHub CLI (`sudo pacman -S --needed github-cli git gnupg`), authenticate (`gh auth login`), then from this directory:

```bash
git init -b main
git add .
git commit -m 'Initialize personal Arch AppImage repository'
gh repo create shunsui18/arch-repo --private --source=. --remote=origin --push
```

Use private visibility while reviewing redistribution permissions. Aurora upstream identifies its licence as Apache-2.0; verify and include required notices for its binary and bundled components. Hayase and the supplied icons need separate permission review. Private GitHub Releases are not directly accessible to standard pacman without authenticated hosting. Only make this repository public once redistribution is permitted and licence obligations are met. Alternatively use the local build above without publishing any binaries.

## Enable signed releases (only after permission review)

Create a dedicated signing key in an isolated local GnuPG keyring. The example creates an unprotected CI-only signing key: protect the exported private key and never commit it. Keep a secure offline backup. Do not use your personal signing key.

```bash
export GNUPGHOME=$(mktemp -d)
chmod 700 "$GNUPGHOME"
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'shunsui18 Arch Repository' ed25519 sign 2y
FPR=$(gpg --with-colons --list-secret-keys | awk -F: '$1=="fpr" {print $10; exit}')
printf 'Signing fingerprint: %s\n' "$FPR"
gpg --armor --export "$FPR" > "$HOME/shunsui18-repo-key.asc"
gpg --armor --export-secret-keys "$FPR" | gh secret set REPO_SIGNING_KEY
gh variable set REPO_SIGNING_FINGERPRINT --body "$FPR"
# Back up the isolated keyring securely before deleting it or leaving this shell.
unset GNUPGHOME
```

After confirming binary and icon redistribution rights and adding applicable licence notices to the recipes, enable publishing:

```bash
gh variable set ENABLE_BINARY_PUBLISH --body true
gh workflow run update.yml
```

Inspect the Actions run and release before configuring pacman. The workflow signs both packages and databases. Old package assets are retained; prune obsolete assets manually. Release asset replacement is not atomic: a client may need to retry if it synchronizes during publishing. No binary redistribution happens by default.

## Add public repository to Arch

After the first successful release, import the public key saved locally during key creation. Verify its fingerprint against the printed signing fingerprint before trusting it.

```bash
sudo pacman-key --add ~/shunsui18-repo-key.asc
sudo pacman-key --finger
sudo pacman-key --lsign-key YOUR_VERIFIED_FINGERPRINT
```

Append to `/etc/pacman.conf`:

```ini
[shunsui18]
SigLevel = Required
Server = https://github.com/shunsui18/arch-repo/releases/download/repo-$arch
```

```bash
sudo pacman -Syu
sudo pacman -S shunsui18/aurora-appimage shunsui18/hayase-appimage
```

Future updates use `sudo pacman -Syu` or Topgrade. Existing user-level `.desktop` files and launchers may shadow the packaged ones. Back up those old files after checking the new packages work; leave application settings intact. Remove old custom updater commands from Topgrade. The packages install launchers in `/usr/bin`, desktop entries under `/usr/share/applications`, icons under `/usr/share`, and untouched AppImages under `/opt`. Hayase retains its protocol declaration and receives URL arguments through `%u` (upstream handling still needs runtime verification). No post-install script is necessary for these assets.

## Status

Starter implementation; live upstream downloads, Arch package builds, runtime dependencies, signing, and GitHub Actions publishing require first-run verification. The Hayase package licence is marked custom pending review. The release workflow is intentionally opt-in for publishing.

## Optional XLibrary package

XLibrary is proprietary. The public repository does not enable XLibrary binary publication by default. Confirm permission to redistribute the application and its icon before adding its artwork or enabling publication.

- Add the original new `xlibrary.png` (256 × 256 RGBA PNG extracted from the Windows portable executable) at `packages/xlibrary-appimage/xlibrary.png`.
- Set the repository Actions variable `ENABLE_XLIBRARY_PUBLISH` to `true` only after permission is confirmed. Keep the existing `ENABLE_BINARY_PUBLISH` and signing configuration.
- Run the workflow from the Actions tab. The builder reads `https://dl.xlibrary.app/latest-linux.yml`, validates the x86_64 AppImage URL and SHA-512, and packages the unchanged binary.
- Once published, install using `sudo pacman -Syu xlibrary-appimage`. The launcher is `/usr/bin/xlibrary`; the desktop entry registers the `xlibrary://` scheme and uses `/usr/share/pixmaps/xlibrary.png`.

The application's own updater is not patched or disabled; the root-owned AppImage is managed by pacman. Check the application's preferences for a supported way to disable its own application updates. Turning the opt-in variable off does not delete previously published release assets.
