# OddsQ Domain Setup

VPS side is configured.

Current live IP:

```text
3.6.87.128
```

Nginx site root:

```text
/home/ubuntu/pmn
```

Nginx config:

```text
/etc/nginx/sites-available/oddsq
/etc/nginx/sites-enabled/oddsq
```

Required DNS records in the domain provider panel:

```text
Type: A
Name: @
Value: 3.6.87.128

Type: A
Name: www
Value: 3.6.87.128
```

Remove any existing `127.0.0.1` A records for `@` and `www`.

After DNS resolves to `3.6.87.128`, run:

```bash
/home/ubuntu/pmn/scripts/enable_oddsq_https.sh
```

Expected final URLs:

```text
https://oddsq.com
https://www.oddsq.com
```
