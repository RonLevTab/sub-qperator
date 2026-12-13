import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { MailAccount, MailProvider } from "../../api/types";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { STATIC } from "../../lib/env";

const PROVIDERS: { provider: MailProvider; label: string }[] = [
  { provider: "microsoft", label: "Outlook" },
  { provider: "google", label: "Gmail" },
];

/** Mailboxes that connect in one click: the provider's sign-in page, then IMAP with OAuth. */
export function MailSignIn({ onChanged }: { onChanged: () => void }) {
  const [accounts, setAccounts] = useState<MailAccount[]>([]);
  const [busy, setBusy] = useState<MailProvider | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [params, setParams] = useSearchParams();
  const connected = params.get("connected");
  const failed = params.get("oauth_error");

  useEffect(() => {
    if (!STATIC) api.mailAccounts().then(setAccounts, (e: Error) => setError(e.message));
  }, []);

  const connect = async (provider: MailProvider) => {
    setBusy(provider);
    setError(null);
    try {
      window.location.assign((await api.startMailSignIn(provider)).url);
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  };
  const disconnect = async (provider: MailProvider) => {
    setBusy(provider);
    setError(null);
    try {
      setAccounts(await api.disconnectMail(provider));
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };
  const dismiss = () => {
    params.delete("connected");
    params.delete("oauth_error");
    setParams(params, { replace: true });
  };
  const unset = accounts.filter((a) => !a.configured && !a.connected);

  return (
    <div className="signin">
      <div className="signin__row">
        {PROVIDERS.map(({ provider, label }) => {
          const account = accounts.find((a) => a.provider === provider);
          if (account?.connected)
            return (
              <p key={provider} className="signin__done">
                <Icon name="check" size={14} />
                {label}: {account.address}
                <Button size="sm" write disabled={busy !== null} onClick={() => disconnect(provider)}>
                  Disconnect
                </Button>
              </p>
            );
          return (
            <Button
              key={provider}
              write
              disabled={busy !== null || (account !== undefined && !account.configured)}
              onClick={() => connect(provider)}
            >
              {busy === provider ? "Opening sign-in" : `Connect ${label}`}
            </Button>
          );
        })}
      </div>
      {unset.length > 0 && (
        <p className="faint signin__hint">
          {unset.map((a) => a.label).join(" and ")} {unset.length > 1 ? "need" : "needs"} a one-time app registration:{" "}
          {unset.map((a) => a.client_id_env).join(", ")} in .env, see docs/connect-mail.md.
        </p>
      )}
      {connected && (
        <p className="signin__ok" role="status">
          <Icon name="check" size={14} />
          Connected {connected}: its new mail comes into Orders.{" "}
          <button type="button" className="link" onClick={dismiss}>
            Dismiss
          </button>
        </p>
      )}
      {(failed || error) && (
        <p className="alert sect__alert" role="alert">
          {failed ?? error}
        </p>
      )}
    </div>
  );
}
