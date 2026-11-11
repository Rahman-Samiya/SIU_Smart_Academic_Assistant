export function FullPageLoader() {
  return (
    <div className="grid min-h-screen place-items-center" role="status" aria-live="polite">
      <div className="flex flex-col items-center gap-4">
        <div className="grid h-16 w-16 place-items-center rounded-full bg-white ring-1 ring-line">
          <img src="/siu-logo.png" alt="" className="h-12 w-12 animate-pulse" />
        </div>
        <span className="eyebrow">Opening your panel…</span>
      </div>
    </div>
  );
}
