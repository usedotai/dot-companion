# Install and update

The alpha ships as source. There is no public package registry release, signed app or automatic download feed yet. Use a reviewed checkout or source archive from this repository.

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
