/** A club's logo on its color (ClubLogo), for every page that lists clubs. */
export const CLUB_LOGO_CSS = `
.ont-logo { flex: none; display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; background: var(--team); color: var(--team-ink); font-size: var(--ot-text-xs); font-weight: 700; overflow: hidden; }
.ont-logo img { width: 28px; height: 28px; object-fit: contain; }
.ont-logo-letters span::before { content: attr(data-letters); }
`;
