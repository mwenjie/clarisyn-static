# Clarisyn static website

The original Kadence static HTML, CSS and images are retained. The Services page explains the business-first delivery method across six services, with illustrative energy and utilities scenarios, business and technical accelerators, deliverables and success measures. The Industries page connects electricity value-chain functions to these services. The Contact page uses a small same-origin Python API rather than WordPress AJAX.

## Contact form deployment (LXC / Docker)
The existing Nginx container publishes port `8085`; its static content mount is unchanged. The Compose file now also builds a private contact API and mounts a small Nginx configuration that routes `/api/contact` to it. The API does not expose a host port.

After merging the feature PR, connect to the LXC:

```sh
cd /mnt/user/appdata/clarisyn
git status -sb
git pull --ff-only
# Create the SMTP config outside the publicly served site directory.
umask 077
cp -n deploy/contact.env.example ../clarisyn-contact.env
chmod 600 ../clarisyn-contact.env
```

Edit `/mnt/user/appdata/clarisyn-contact.env` with the SMTP settings from your email provider. In particular, set the real SMTP host, authentication details (if the provider requires them), and a verified `SMTP_FROM` address. The default destination is `contact@clarisyn.com.au`. Use `starttls` on port 587 or `ssl` on port 465, as required by the provider. Do not commit credentials or send them in chat.

```sh
docker compose config --quiet
docker compose up -d --build
docker compose ps
curl -I http://localhost:8085/
curl -I http://localhost:8085/services/
curl -I http://localhost:8085/.git/config
```

The first two page requests should return HTTP 200; the private Git config should return 404. Nginx may be recreated to load the new route, so expect a brief interruption. If your existing container was created under a different Compose project, inspect its Compose labels before replacing it.

Open the public contact page and submit a test enquiry yourself. Confirm it arrives in the inbox; a successfully accepted SMTP submission is not a guarantee of delivery. Use the displayed email link if the provider is temporarily unavailable. The API protects against basic bot traffic with an empty honeypot, request/field limits, an origin allowlist, and bounded rate limits (three attempts per sender per 15 minutes; eight submissions per minute and 80 per 24 hours globally). It never publishes SMTP credentials or records form data in its application logs. The limits are in memory and reset on restart. For significant abuse, add Cloudflare rate limiting or a challenge at the edge.

## Tests
From the repository root, Python 3.12 or compatible Python 3 is sufficient:

```sh
python -m unittest discover -s tests -v
```

Tests exercise the HTTP endpoint, validation, mail construction, mock SMTP, failure handling, throttling, and static links. No real email is sent. The form UI can also be tested with Node.js: `node --test tests/contact.test.cjs`. For local visual preview without Docker, `python -m http.server 8000` serves pages but does not run the contact API.

The existing author archive's WordPress search and obsolete export metadata will be handled separately.
