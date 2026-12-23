# Zondex Python SDK

[![PyPI](https://img.shields.io/pypi/v/zondex.svg)](https://pypi.org/project/zondex/)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://pypi.org/project/zondex/)
[![CI](https://github.com/blureshot/zondex-python/actions/workflows/ci.yml/badge.svg)](https://github.com/blureshot/zondex-python/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/blureshot/zondex-python/blob/main/LICENSE)

Official Python client for the [Zondex](https://zondex.io/) REST API. Zondex is a website technology catalog: it returns the tech stack, DNS services, mail provider, public contacts and company data of a website. API access is included on every paid plan from $29 a month, and one-time credits start at $19.

- Count and preview websites by platform, technology, country, mail provider and other filters, no key needed
- Look up one domain, or enrich up to 1,000 domains per call with 40 fields each
- Export a filtered list to CSV or JSONL
- Typed exceptions, Python 3.9+, no third-party dependencies

## Install

```bash
pip install zondex
```

## Quick start

`count` and `preview` work without an API key:

```python
from zondex import ZondexClient

client = ZondexClient()

print(client.count(platform="shopify", country="US")["count"])

for row in client.preview(platform="shopify", has_email=True)["rows"]:
    print(row["domain"], row["technologies"])
```

For the other methods, create a key in the [Zondex dashboard](https://zondex.io/app/api/) and pass it to the client or set `ZONDEX_API_KEY`:

```python
client = ZondexClient(api_key="zv_live_YOUR_KEY")

print(client.account()["balance"])
```

## Methods

| Method | What it returns | Credits |
| --- | --- | --- |
| `count(**filters)` | Exact number of matching websites | Free, no key |
| `preview(**filters)` | Fixed sample of up to 20 websites, emails partly hidden | Free, no key |
| `lookup(domain)` | Technologies, mail provider, DNS records and public contacts of one domain | 1 per new domain in 24 hours |
| `enrich(domains)` | All 40 fields for up to 1,000 domains | 1 per domain found |
| `export(filters, fmt="csv", rows=N)` | Download link for a CSV or JSONL file | 1 per row |
| `account()` | Credit balance and plan | Free |

Every method returns the JSON response as a `dict`. The SDK does not retry requests on its own, because some of them use credits.

### Look up one domain

```python
site = client.lookup("buffer.com")
print(site.get("platform"), site.get("technologies"), site.get("mx_provider"))
```

A free account includes 10 lookups a month with contacts masked. Accounts with credits get full contacts.

### Enrich a list of domains

```python
result = client.enrich(["buffer.com", "typeform.com"])

for row in result["rows"]:
    print(row["domain"], row["organization"], row["dns_saas"])

print("not found:", result["not_found"])
print("credits left:", result["balance"])
```

Domains that are not in the catalog are free. For large batches use a longer timeout, for example `ZondexClient(timeout=90)`.

### Export a filtered list

```python
job = client.export(
    {"platform": "shopify", "country": "US", "has_email": True},
    fmt="csv",
    rows=500,
)
print(job["credits_used"], job["download_url"])
```

`rows` is required and caps what you spend. The file is shorter if fewer websites match or your balance is lower. Download links expire and have a download limit, so save the file.

## Filters

`count`, `preview` and `export` accept the same filters. Several values can be a list or a comma-separated string.

| Filter | Example |
| --- | --- |
| `platform` | `"shopify"`, `["wix", "webflow"]` |
| `with_`, `without` | Technology names: `with_="Klaviyo"`. The underscore is needed because `with` is a Python keyword |
| `country` | ISO code of the hosting country: `"US"` |
| `mx` | `google`, `microsoft`, `zoho`, `cloudflare`, `other`, `none` |
| `lang`, `tld`, `q` | `"en"`, `"de"`, a word in the domain name |
| `has_email`, `has_phone`, `has_social`, `has_linkedin` | `True` |
| `has_checkout`, `has_pricing`, `has_careers`, `has_blog` | `True` |
| `industry`, `employees`, `revenue`, `org_country` | `employees="51-200"` |

The full set is in `zondex.FILTERS`. An unknown filter name raises `ValueError` before any request is sent, so a typo cannot widen a paid export.

## The 40 fields

| Group | Fields |
| --- | --- |
| Website | `domain`, `tld`, `title`, `language`, `country`, `http_status` |
| Tech stack | `platform`, `technologies` |
| DNS and SaaS | `mx_provider`, `mx_records`, `dns_saas` |
| Public contacts | `public_email`, `other_public_emails`, `primary_email_type`, `email_observed_utc`, `phone` |
| Organization | `organization`, `organization_country`, `business_country`, `place_country`, `industry`, `wikidata_id`, `reported_employees`, `employees_year`, `reported_revenue`, `currency_code`, `revenue_year`, `organization_source` |
| Social and app links | `linkedin`, `instagram`, `facebook`, `twitter`, `tiktok`, `youtube`, `github`, `app_store`, `play_store` |
| Signals | `signals` |
| Scan | `scanned_at`, `release_id` |

A field is empty when no public value was found. Email deliverability is not tested.

## Errors

| Exception | When |
| --- | --- |
| `ZondexAuthError` | HTTP 401 or 403: key missing, invalid or revoked |
| `ZondexPaymentRequiredError` | HTTP 402: enrichment needs more credits than the balance, none taken |
| `ZondexRateLimitError` | HTTP 429: see `retry_after` (seconds, or `None`) |
| `ZondexError` | Base class: other API errors, timeouts and network failures |

```python
import time
from zondex import ZondexPaymentRequiredError, ZondexRateLimitError

try:
    result = client.enrich(["buffer.com"])
except ZondexRateLimitError as e:
    time.sleep(e.retry_after or 60)
except ZondexPaymentRequiredError:
    print("Add credits: https://zondex.io/pricing/")
```

Every exception has `status_code`, `code` and `response`.

## Pricing

1 credit is 1 website returned. Every paid option includes all detected technologies, exports, the REST API and the MCP server.

| Option | Price | Credits |
| --- | --- | --- |
| Starter | $29 a month | 5,000 a month |
| Pro | $79 a month | 25,000 a month |
| Agency | $199 a month | 100,000 a month |
| Top-up | $19 one time | 2,000, never expire |
| Top-up | $49 one time | 7,500, never expire |

Prices are in USD, and VAT or sales tax may be added at checkout. Monthly plans can be cancelled at any time. Current prices: https://zondex.io/pricing/

## Remote MCP server for AI agents

Zondex also runs a remote MCP server with the tools `count_domains` and `lookup_domain`. It needs no local install and does not use this package.

Claude Code:

```bash
claude mcp add --transport http zondex https://zondex.io/mcp/ \
  --header "Authorization: Bearer zv_live_YOUR_KEY"
```

Cursor (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "zondex": {
      "type": "http",
      "url": "https://zondex.io/mcp/",
      "headers": { "Authorization": "Bearer zv_live_YOUR_KEY" }
    }
  }
}
```

The header is optional. Without a key, contacts are masked and the rate limit is lower.

## Development

```bash
python -m pip install -e . ruff build
ruff check .
python -m unittest discover -s tests -v
python -m build
```

## Links

- [API and MCP documentation](https://zondex.io/api/)
- [Bulk enrichment in the browser](https://zondex.io/tools/enrich/)
- [Free website technology lookup](https://zondex.io/tools/lookup/)
- [Service status](https://zondex.io/status/)
- [Refund policy](https://zondex.io/refund-policy/)

## License and operator

MIT, see [LICENSE](https://github.com/blureshot/zondex-python/blob/main/LICENSE).

Zondex is operated by BuildTM LLC, 1209 Mountain Rd Pl NE, Ste N, Albuquerque, NM 87110, USA. Support: support@zondex.io
