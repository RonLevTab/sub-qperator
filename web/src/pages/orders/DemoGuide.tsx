/** What the static demo is, and how to read your own mail with your own key. */
export function DemoGuide() {
  return (
    <section className="card guide" aria-label="How to use this demo">
      <p className="guide__lead">
        A sample freight desk: its customers, past orders and mailbox are made up, and every reading was recorded.
      </p>
      <ol className="guide__steps">
        <li>
          <strong>Look.</strong> Open an order. Each value says where it came from: this mail, the customer's past orders, or a notice from an old mail.
        </li>
        <li>
          <strong>Read your own mail.</strong> Clone the repo, put your SubQ key in <code>.env</code>, run{" "}
          <code>docker compose up</code> and drop a mail under New order. The key stays on your machine.
        </li>
        <li>
          <strong>Use it on your desk.</strong> Add your tables under Settings, connect your mailbox, and send orders
          out as files or to a webhook.
        </li>
      </ol>
    </section>
  );
}
