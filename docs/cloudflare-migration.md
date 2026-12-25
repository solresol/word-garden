# Cloudflare migration — reversible canary stage

The existing four production sites and Merah deployment remain untouched by this branch. This stage uses separate **Workers Static Assets** projects with no Worker JavaScript, no routes or custom domains, and no R2/database. All builds use GitHub-hosted Ubuntu runners (as the existing deploy and publish jobs already do). The canaries carry a noindex response header; their canonical links, cross-garden navigation and feeds intentionally keep the real URLs. Keep editorial generation, Monday publication and `content/state.json` unchanged.

## Test without credentials

```sh
python -m unittest discover -s tests -v
python scripts/build.py --today "$(TZ=Australia/Sydney date +%F)"
python scripts/verify.py dist
python scripts/prepare_cloudflare.py dist
npx --yes wrangler@4.177.0 deploy --config infra/cloudflare/pie.json --dry-run
```

Do the Wrangler dry run for all four site keys. The preparation script checks the 20,000-file and 25 MiB per-file Workers Free limits, refuses hidden/symlink paths, and only uploads verified generated output. Inspect project allowance and free plan use before creating Workers. Static requests do not require a Worker script; see [Cloudflare billing/limits](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) and [platform limits](https://developers.cloudflare.com/workers/platform/limits/). Do not upgrade billing or add a charged product for this migration.

## Canary upload, once access is available

1. Merge **only** this inert, manually dispatched workflow/config branch to main after review, without changing the existing SSH workflow. GitHub registers workflow-dispatch only when the workflow file is present on the default branch.
2. Reserve four distinct names `word-garden-pie-canary`, `word-garden-esperanto-canary`, `word-garden-toki-canary`, `word-garden-solresol-canary` after a read-only check that none conflicts with existing applications. The four configs never include production routes.
3. Provision an account-scoped Workers deployment (Workers Scripts Write, Account Read as required) token, with no API token minting or global key. Keep it only as the repository Actions secret `WORD_GARDEN_CLOUDFLARE_API_TOKEN`; preferably limit that token to the four intended Workers if the account's token policies support it. Set repository variables `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_WORKERS_SUBDOMAIN`. Do not store credentials in repository files, workflow logs or chat. Confirm the account's existing workers.dev subdomain.
4. Dispatch `Prepare Cloudflare Word Garden canaries` from main with `publish_canaries` false first; this has no account side effects and needs no credentials. After success, select true to upload the four separate `workers.dev` canaries only. The upload stage completes all four isolated Workers before the separate HTTP verification stage. The default `verify_public_http: true` verifies revision/date/headword and byte-exact HTML/archive (including current word), Rootle JavaScript, CSS, JSON/RSS/sitemap, favicon, graphs, Solresol data, and custom 404 status. If the public client is denied (for example Cloudflare error 1010), do not retry it or disguise the client. With `verify_public_http: false`, the run is an upload-only diagnostic, explicitly not cutover approval; arrange independent authorized verification. Check visual rendering and Rootle gameplay from these URLs. Test cross-garden navigation after cutover because canaries intentionally use production canonical URLs.
5. If a canary fails, investigate and fix it; there is no production traffic to undo. No live DNS operation is present in this workflow. Keep the old site authoritative until all four independently pass.

## Production cutover (separate reviewed change)

Prepare the production variant from the proven config. Choose either new, explicit production names or reuse the successful canaries; avoid any conflict with pre-existing Workers. Remove the canary-only noindex header for production (retain MIME rules) and disable `workers.dev` on production when the custom domains are ready. Keep explicit HTTPS custom domain routes only for `pie.symmachus.org`, `esperanto.symmachus.org`, `toki.symmachus.org`, and `solresol.symmachus.org` respectively. Snapshot each old DNS record and applicable route (type, value, proxied flag, TTL, record ID) and retain both the snapshot and the current Merah artifact for rollback. Before adding a custom domain, check current Cloudflare's collision guidance and record whether the existing A record must be removed/changed. Do **not** use `scripts/ensure_cloudflare_dns.sh --apply` for the new origin: it would point these names back to Merah. Existing clients' DNS, mail, and all other hostnames must remain untouched.

Make one reversible hostname change at a time. Confirm valid TLS, global HTTPS responses and run `python scripts/verify_cloudflare.py <site> https://<site>.symmachus.org` against the same complete digest-checked build. Verify feeds, archive and Rootle directly. If any check fails, detach the new custom domain/route, restore exactly the saved former A record and proxy/TTL settings, check resolution, and stop. Keep a functioning Merah fallback until all four succeed. No deleting old vhosts or credentials until a stable observation period and explicit cleanup direction.

After successful cutover, replace the production SSH/rsync steps in `.github/workflows/deploy.yml` with tested Cloudflare deployment plus public verification; retain its filename, main push path, concurrency and manual dispatch to preserve the weekly publisher's dispatch. Keep personal vault and CI credentials distinct. Update `docs/deployment.md` and README to reflect Cloudflare, then update the scheduled Codex Cloud curator's deployment verification wording without changing its editorial instructions or cadence. Verify that the next automatic Monday publication updates each Cloudflare site's `build.json` and `api/today.json` using GitHub-hosted runners even with Merah unavailable. Only then consider removing the original deploy credentials and Merah vhost after separate approval.
