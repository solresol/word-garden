# Deployment

## Cloudflare production

GitHub-hosted `Deploy Word Garden` uploads verified static assets to the four existing Workers. Exact dashboard-managed routes are `pie.symmachus.org/*`, `esperanto.symmachus.org/*`, `toki.symmachus.org/*`, and `solresol.symmachus.org/*`, each on its corresponding `word-garden-<site>-canary` Worker. The pre-existing proxied A records are retained as a reversible Merah fallback. Wrangler production configs omit route keys, set `workers_dev=false` and `preview_urls=false`, and must not change the dashboard routes.

GitHub Actions uses repository secret `WORD_GARDEN_CLOUDFLARE_API_TOKEN` (Individual Workers Editor limited to those four Workers), variable `CLOUDFLARE_ACCOUNT_ID` and `WORD_GARDEN_PRODUCTION_ACTIVE=true`. No new account or zone-wide credential is needed for routine asset deployment. Rotate the narrowly scoped token before its recorded expiry; never commit it or print it. `Deploy Word Garden` continues to run on ordinary main pushes and the publisher’s manual dispatch, and compares public bytes, MIME and indexability to the built files. Only the pre-existing Cloudflare zone Web Analytics beacon injected into public HTML is normalized; all other content must match exactly. The four `workers.dev` URLs and preview URLs are disabled in production. The canary workflow cannot upload once activation is true.

If rollback is necessary, first confirm Merah can actually serve the preserved content. Remove only the four new exact Worker routes; original DNS records need no changes. Verify the four public hostnames, then restore the previous SSH deployment workflow if needed and clear the production activation variable. Do not remove the Workers or former Merah credentials during the initial observation period.

## Legacy host layout (rollback only)

Static files are published as `wordgarden:wordgarden` to:

```text
/var/www/vhosts/pie.symmachus.org/htdocs/
/var/www/vhosts/esperanto.symmachus.org/htdocs/
/var/www/vhosts/toki.symmachus.org/htdocs/
/var/www/vhosts/solresol.symmachus.org/htdocs/
```

The required OpenBSD `httpd` blocks are in `infra/httpd.conf`. They deliberately omit directory indexes and CGI.

On `merah`, these blocks live in `/etc/httpd-word-garden.conf`, included by the administrator-owned `/etc/httpd.conf`. The location rules supply SVG, RSS, and sitemap media types missing from the host's global type table. An HTTP 200 response alone is insufficient: browsers cannot display SVG images served as `application/octet-stream`. Keep these rules when updating the included file, validate with `httpd -n`, and reload only after validation passes. SVG URLs include the build revision so browsers and Cloudflare do not reuse older responses with incorrect media types.

After an administrator adds the blocks:

```sh
doas httpd -n
doas rcctl reload httpd
```

## Legacy DNS (rollback only)

The original proxied `A` records for the four hostnames point to the same origin IPv4 address as the existing Symmachus sites on `merah`:

```text
pie.symmachus.org
esperanto.symmachus.org
toki.symmachus.org
solresol.symmachus.org
```

Verify both Cloudflare’s API result and public resolution. A dashboard form or successful API request is not enough by itself.

The repository helper defaults to check-only mode and reads `ZoneID:` / `API token:` from `~/.cloudflare` without printing the credential. If `ZoneID:` is absent, it falls back to a zone-name lookup, which requires `Zone Read` in addition to DNS access:

```sh
scripts/ensure_cloudflare_dns.sh --check
scripts/ensure_cloudflare_dns.sh --apply
```

It changes only the four explicit `A` records, keeps them proxied, refuses ambiguous duplicate records, and currently expects the live `merah` origin IPv4 `59.167.239.92`. Override that after a host move with `WORD_GARDEN_ORIGIN_IPV4`.

## Legacy GitHub secrets (rollback only)

The dedicated key’s public half belongs in `/home/wordgarden/.ssh/authorized_keys`; its private half belongs only in the repository Actions secret `DEPLOYMENT_SSH_KEY`.

Capture the host key from a trusted existing SSH connection and store the complete known-hosts line in `DEPLOY_KNOWN_HOSTS`. The workflow does not use `StrictHostKeyChecking=no`.

## Manual fallback

From an authorised checkout whose SSH key is accepted by the service account:

```sh
DEPLOY_USER=wordgarden DEPLOY_HOST=merah.cassia.ifost.org.au scripts/deploy.sh
```

## Release evidence

A completed release requires all of the following:

- tests and generated-link/feed verification pass;
- the Actions deploy job passes;
- each public Cloudflare endpoint contains `build.json` for the intended revision;
- all four public HTTPS roots and feeds return 200;
- the public pages show the intended `today.json` date and headword.
