# Connect a mailbox in one click

Settings › Connectors has **Connect Outlook** and **Connect Gmail**. A press opens the provider's sign-in page. You
choose the order mailbox and agree, and you come back to SUB-Qperator. From then on, the new mail in that mailbox's
inbox is read over IMAP with OAuth, every 30 seconds by default.

Each button needs an app registered once in your own Microsoft or Google account: it is free and takes about ten
minutes. Without one, the button says what is missing, and mail still comes in by upload, paste, a folder,
a forwarding rule or IMAP with a password.

The refresh token is kept in the data folder (`var/secrets.env`, readable by its owner only), never in the profile
or in git. **Disconnect** removes it and the connector.

## Outlook and Microsoft 365

1. In the Azure portal, open **Microsoft Entra ID › App registrations › New registration**.
   - Name: SUB-Qperator.
   - Supported account types: **Accounts in any organizational directory and personal Microsoft accounts**.
   - Redirect URI: platform **Web**, `http://localhost:8000/api/oauth/microsoft/callback`.
2. **Certificates & secrets › New client secret**: copy its value.
3. Optional: under **API permissions** add Microsoft Graph, delegated: `IMAP.AccessAsUser.All`, `offline_access`,
   `openid`, `email`. SUB-Qperator asks for these when you sign in either way.
4. In `.env`:

   ```
   SUB_QPERATOR_MS_CLIENT_ID=<Application (client) ID>
   SUB_QPERATOR_MS_CLIENT_SECRET=<the secret's value>
   ```

5. Restart SUB-Qperator, open Settings › Connectors and press **Connect Outlook**.

For a company mailbox, an administrator may have to consent for the organisation, and IMAP must be allowed for
that mailbox. Personal Outlook.com accounts work too.

## Gmail and Google Workspace

1. In the Google Cloud console, create a project. Open **APIs & Services › OAuth consent screen**: user type
   External, publishing status Testing, and add the order mailbox's address as a test user.
2. Open **Credentials › Create credentials › OAuth client ID**: type **Web application**, authorised redirect
   URI `http://localhost:8000/api/oauth/google/callback`.
3. In `.env`:

   ```
   SUB_QPERATOR_GOOGLE_CLIENT_ID=<client ID>
   SUB_QPERATOR_GOOGLE_CLIENT_SECRET=<client secret>
   ```

4. Restart SUB-Qperator and press **Connect Gmail**. In the mailbox's own settings IMAP must be on.

While the Google app is in Testing, Google limits how long a refresh token lasts. When mail stops coming in,
press Connect again.

## Another address than localhost

When SUB-Qperator runs at another address, register that callback URL instead and set
`SUB_QPERATOR_PUBLIC_URL=https://your.host`.
