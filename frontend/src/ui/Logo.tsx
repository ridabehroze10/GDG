// Layered-glass mark: two offset sapphire glass tiles with three compressing bars (full → optimized context).
export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <defs>
        <linearGradient id="te-g1" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#60A5FA" /><stop offset="1" stopColor="#1D4ED8" /></linearGradient>
        <linearGradient id="te-g2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#F1F5FF" stopOpacity=".95" /><stop offset="1" stopColor="#93C5FD" stopOpacity=".85" /></linearGradient>
      </defs>
      <rect x="7" y="2.5" width="22.5" height="22.5" rx="6.5" fill="#1D4ED8" fillOpacity=".28" stroke="#93C5FD" strokeOpacity=".35" />
      <rect x="2.5" y="7" width="22.5" height="22.5" rx="6.5" fill="url(#te-g1)" fillOpacity=".92" />
      <rect x="2.5" y="7" width="22.5" height="22.5" rx="6.5" fill="none" stroke="#F1F5FF" strokeOpacity=".25" />
      <rect x="7.5" y="12" width="12.5" height="2.4" rx="1.2" fill="url(#te-g2)" />
      <rect x="7.5" y="17" width="9" height="2.4" rx="1.2" fill="url(#te-g2)" opacity=".85" />
      <rect x="7.5" y="22" width="5.5" height="2.4" rx="1.2" fill="url(#te-g2)" opacity=".7" />
    </svg>
  );
}

export function Brand({ sub = true }: { sub?: boolean }) {
  return (
    <div className="brand">
      <LogoMark />
      <div>TokenEquity{sub && <small>Compress tokens, not intelligence</small>}</div>
    </div>
  );
}
