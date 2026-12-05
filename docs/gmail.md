# Connect Gmail

Create a Google desktop OAuth client in your own Google Cloud project, enable Gmail API access, and configure its consent screen and test users. Enter that client's ID and secret in Settings → Connections → Gmail, then connect in Google's browser flow. This alpha does not supply a shared OAuth application.

The flow uses PKCE and an expiring local callback. It requests Gmail read and send scopes. Connection → Test checks your profile without sending mail. Tokens use the configured local credential store and can refresh while Companion runs. The default is an owner-only file; optional OS storage is described in [isolation and credentials](isolation.md).

Reading mail returns untrusted content to the agent. Sending requires approval of the exact recipient, subject and body. A lost send response is not proof of failure; inspect Sent mail before trying again.

Disconnect or revoke the app in your Google account to withdraw access. Protocol tests cover expiry and invalid authorization; live account acceptance has not been completed in this alpha. Google may impose additional verification requirements for a broadly distributed OAuth client.
