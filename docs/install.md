# Install and update

The alpha has one-command installers for Mac and Windows x64. There is no npm/PyPI package or signed consumer app yet. The installers download the pinned alpha.8 source release and verify its embedded SHA-256 before running it. They also verify the pinned uv archive used to prepare Python 3.13. No Git, Homebrew, npm or preinstalled Python is required.

## One command to meet your companion

Mac (Apple Silicon or Intel), in Terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/usedotai/dot-companion/v0.1.0-alpha.8/install.sh | bash
```

Windows x64, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/usedotai/dot-companion/v0.1.0-alpha.8/install.ps1 | iex
```

The four progress steps prepare Python, verify Companion, install dependencies and open onboarding. Choose a character and name, then connect a provider and model. Keep the terminal open while Companion runs; Ctrl+C stops it. Hosted models require your provider credentials and may charge for the introduction. No accounts are connected by installation.

To inspect first, download the script and read it before running. For installation without launching a browser, use `bash install.sh --no-open` or `powershell -File install.ps1 -NoOpen`. `--root` / `-Root` selects an absolute installation directory. `--source` / `-Source` is for an explicitly reviewed local checkout and bypasses the release download.

Mac installs under `~/.local/share/dot-companion`; the Windows bootstrap uses `%LOCALAPPDATA%\DotCompanion`. Existing manual Windows installs use a different default root; use `-Root` to update that installation. Shared conversation state remains in `~/.dot-companion` on both platforms. Repeating the same verified release reuses its healthy environment. An update installs beside the prior runtime and only changes the launcher after checks pass. Rollback retains the prior release identity.

Reopen on Mac:

```sh
~/.local/share/dot-companion/dot-companion --open
```

Reopen on Windows:

```powershell
& "$env:LOCALAPPDATA\DotCompanion\dot-companion.cmd" --open
```

Setup logs are in the installation directory (`python-install.log`, `install.log`). A failed installation leaves the previous launcher in place. Retry the same command after resolving connectivity or disk problems. If an installer was killed, confirm it is stopped before removing its `.install-lock` directory. Do not share logs without checking them for private package-index credentials.

Native computer control still requires macOS and Apple developer tools, Screen Recording and Accessibility. Set those up later through **This computer**. Chrome is needed for isolated browser control. Neither is required to meet and chat with Companion. Windows ARM64 is not validated; Linux can use the manual source path below. The installer does not grant system permissions or install a login service automatically.

## Isolated installation

With Python 3.13 installed, run from the source directory:

```sh
python3 scripts/install.py
~/.local/share/dot-companion/dot-companion --open
```

The installer creates a separate Python environment, installs the locked runtime dependencies and this source, then runs read-only diagnostics before switching the launcher. It does not use administrator access, start a service, connect accounts or replace your state. Python 3.11 and newer are supported by the source; the lock is tested with 3.13.

On Windows, use `py -3.13 scripts/install.py`, then run `%USERPROFILE%\.local\share\dot-companion\dot-companion.cmd --open`. This path has fixture coverage, not a live Windows acceptance run. Native computer control is macOS-only.

## Update or roll back

Run `python3 scripts/install.py --source /path/to/reviewed/new/source` for a new version. The current process keeps its old runtime until you quit and reopen it. The installer retains the previous runtime:

```sh
python3 scripts/install.py --rollback
```

Rollback switches code, not your data. Back up `~/.dot-companion` before an upgrade that changes its database schema. Never run two instances with the same state directory. Old runtimes are retained deliberately; remove one only after stopping its processes and confirming you no longer need rollback.

This is an explicit local source update. It does not fetch or trust an unsigned remote update manifest.

## Keep it running

After installation:

```sh
~/.local/share/dot-companion/dot-companion service install --start
~/.local/share/dot-companion/dot-companion service status
```

This creates a user login service: LaunchAgent on macOS, a systemd user unit on Linux, or an interactive Scheduled Task on Windows. The service listens only on localhost. No administrator account is required. `status` reports the service definition, not connection health. Use Connections and `doctor` to inspect capabilities.

Remove it with `dot-companion service remove`. State, conversations and credentials remain. Use the same `--home` and `--port` for service commands as for your intended instance. Do not start it on a port already used by another preview.

Services refer to a specific Python runtime. After a source update, remove and reinstall the service using the new launcher. The app can work with its browser window closed, but the computer must remain on, awake and logged in. Native app control also requires an unlocked desktop. No cloud worker or wake-from-sleep service is included.
