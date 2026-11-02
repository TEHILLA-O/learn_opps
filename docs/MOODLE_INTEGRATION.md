# Moodle integration

Moodle 5.3 LTS is the platform. It requires PHP 8.3 and MariaDB 11.4, MySQL 8.4, or PostgreSQL 17. This repository uses MariaDB 11.4 and `moodlehq/moodle-php-apache:8.3`, the Moodle HQ development image. Moodle itself is GPL-3.0 and is downloaded at bootstrap; it is not vendored here.

The image serves `/var/www/html/public` when that directory exists, which it does for Moodle 5.1 and later.

## Start

```powershell
docker compose up -d moodle-db moodle
docker compose run --rm --entrypoint bash moodle -lc "test -f /var/www/html/version.php || (curl -fsSL -o /tmp/moodle.tgz https://download.moodle.org/download.php/direct/stable503/moodle-latest-503.tgz && tar -xzf /tmp/moodle.tgz -C /var/www/html --strip-components=1 && chown -R www-data:www-data /var/www/html /var/www/moodledata)"
docker compose exec -u www-data moodle php admin/cli/install.php --non-interactive --agree-license --lang=en --wwwroot=http://localhost:8080 --dataroot=/var/www/moodledata --dbtype=mariadb --dbhost=moodle-db --dbname=moodle --dbuser=moodle --dbpass=moodle-demo-db-1 --fullname='Northstar Learning Institute' --shortname=NLI --adminuser=admin --adminpass='Northstar-admin-demo-1' --adminemail=admin@northstar.test
docker compose exec -u www-data -e LEARNOPS_PUBLIC_BASE_URL=http://localhost:5173 -e LEARNOPS_INTERNAL_BASE_URL=http://backend:8000 -e LEARNOPS_BOOTSTRAP_TOKEN=local-bootstrap-token moodle php /bootstrap/configure.php
```

The first boot downloads Moodle and installs the database. Expect several minutes.

Local demo passwords live in `.env.example`. They are for this workstation only.

## Tool configuration the script writes

| Moodle field | Value |
| --- | --- |
| LTI version | 1.3 |
| Public key type | Keyset URL |
| Public keyset | `http://backend:8000/lti/jwks` (reachable from the Moodle container) |
| Initiate login URL | `http://localhost:5173/lti/login` (the browser) |
| Redirection URI | `http://localhost:5173/lti/launch` |
| Launch container | New window |
| Content-item / Deep Linking | Enabled |
| Assignment and Grade Services | Always |
| Names and Roles | Enabled |
| Email | Not sent |

Moodle's issuer is `http://localhost:8080`. Its authentication, token, and JWKS URLs are under `/mod/lti/`. The deployment id Moodle sends for a manual tool is the tool type id. The script registers that id with LearnOps.

LearnOps rewrites browser-facing Moodle URLs to `http://moodle` when it calls the token or JWKS endpoints from inside Compose (`MOODLE_SERVER_BASE`). The browser still uses `http://localhost:8080`.

## People

| Username | Password | Role |
| --- | --- | --- |
| admin | Northstar-admin-demo-1 | Site administrator |
| amira | Learnops-demo-1 | Teacher in the four demonstration courses |
| imani | Learnops-demo-1 | Student in the four demonstration courses |

Sign in at http://localhost:8080, open **Introduction to Data Analytics**, and add an External tool activity using the preconfigured LearnOps tool. Use the content selector for Deep Linking. Open the activity in a new window if the embedded frame does not return the login cookie.

## Common failures

| Symptom | Cause |
| --- | --- |
| Invalid issuer | Moodle `wwwroot` does not match the registered issuer, including `http` versus `https` and a trailing slash. |
| Unknown deployment | The tool was recreated and the new type id was not registered. |
| Nonce or state error | The launch was replayed, or the state cookie did not come back. Open the tool in a new window. |
| Missing line item | The activity was not inserted with a Deep Linking line item, so grade passback has no target. |
| JWKS fetch failed from Moodle | The keyset URL must be reachable from the Moodle container (`http://backend:8000/lti/jwks`), not only from the browser. |
