# snowandsungames.com

Public GitHub Pages repo for the Snow & Sun studio site. The game repo (`karlnel/SnowAndSun`) is private, and a free GitHub plan cannot host Pages from a private repository, so this repo is the live site.

## After the first deploy

GitHub Pages will first be at `https://karlnel.github.io/snowandsungames/`. Point Namecheap at GitHub, then the same files are `https://snowandsungames.com/`.

## Namecheap DNS

Email forwarding uses MX records. Do not edit or delete MX, and do not delete the SPF TXT (`v=spf1 include:spf.efwd.registrar-servers.com`).

1. [namecheap.com](https://www.namecheap.com/) → Domain List → Manage on `snowandsungames.com` → Advanced DNS.
2. Delete only the parking rows:
   - A record for `@` that points at `192.64.119.24` (or similar)
   - CNAME for `www` that points at `parkingpage.namecheap.com`
3. Add:

   | Type | Host | Value | TTL |
   | --- | --- | --- | --- |
   | A Record | `@` | `185.199.108.153` | Automatic |
   | A Record | `@` | `185.199.109.153` | Automatic |
   | A Record | `@` | `185.199.110.153` | Automatic |
   | A Record | `@` | `185.199.111.153` | Automatic |
   | CNAME Record | `www` | `snowandsungames.com.` | Automatic |

4. If GitHub’s Pages page asks you to verify the domain, add that TXT too.
5. On GitHub → Settings → Pages, wait for the domain check, then tick **Enforce HTTPS**.

## Store URLs (after HTTPS works)

- Site / Marketing: `https://snowandsungames.com`
- Privacy: `https://snowandsungames.com/privacy/`
- Support: `https://snowandsungames.com/support/`
- Ads list: `https://snowandsungames.com/app-ads.txt`
- Pistes (Shred Miles, not linked from the homepage): `https://snowandsungames.com/pistes/index.json` — see `tools/pistes/README.md`

Paste the full Unity app-ads.txt list into `app-ads.txt` before pointing Play / App Store / Unity at this domain. Keep the `ownerdomain=snowandsungames.com` line.