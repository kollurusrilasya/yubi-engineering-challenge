export function Logo({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} role="img" aria-label="APMS logo">
      <rect width="32" height="32" rx="8" fill="rgb(var(--surface))" stroke="rgb(var(--line))" />
      <path d="M6 22 12 14l5 4 9-11" fill="none" stroke="rgb(var(--teal))" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="26" cy="7" r="2.4" fill="rgb(var(--brand))" />
    </svg>
  );
}
