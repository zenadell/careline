/** How an iPhone gets a CareLine that rings while it is closed. `then`: what to do in the CareLine that opens from the icon. */
export function AddToHomeScreen({ then }: { then: string }) {
  const steps = [
    <>Press <i className="bi bi-box-arrow-up" aria-hidden="true" /> <strong>Share</strong> in Safari. (Newer iPhones have it behind the three dots.)</>,
    <>Choose <strong>Add to Home Screen</strong>, then <strong>Add</strong>.</>,
    <>Open <strong>CareLine</strong> from your Home Screen. {then}</>,
  ];
  return (
    <ol className="flex flex-col gap-2 text-left">
      {steps.map((s, i) => (
        <li key={i} className="flex gap-3 text-body-md text-on-surface">
          <span className="shrink-0 w-7 h-7 rounded-full bg-primary text-on-primary font-label text-label-md flex items-center justify-center">{i + 1}</span>
          <span className="pt-0.5">{s}</span>
        </li>
      ))}
    </ol>
  );
}
