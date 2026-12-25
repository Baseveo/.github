# Baseveo

**Baseveo is an open source backend-as-a-service built on Postgres.** One database, and around it everything an application needs: authentication, a generated REST API, realtime, file storage, a web dashboard, a CLI and a TypeScript SDK.

Postgres is the source of truth for permissions. Every request runs with the caller's Postgres role, so the same row level security (RLS) policies protect your tables, your realtime streams and your files. No service reimplements access control.

> Baseveo is in public alpha: the source is open, APIs may still change before 1.0, and it is not ready for production data.

## Highlights

- **Auth**: email and password, magic links and one-time codes, Google and GitHub sign-in (OAuth with PKCE), anonymous sign-in, TOTP second factor, sessions and token refresh.
- **REST API** generated from your schema: filters, relations, upsert, counting, Postgres functions, OpenAPI 3.1 description.
- **Realtime** over WebSocket: row changes filtered by each subscriber's rights, broadcast and presence channels, private channels guarded by RLS.
- **Storage**: buckets and files, signed URLs, per-bucket size and type limits, access decided by Postgres policies.
- **Post-quantum ready**: access tokens carry a hybrid ML-DSA-65 + Ed25519 signature.
- **Detailed errors**: every error says what went wrong, where, and often what to do instead.
- **Self-hostable**: Apache-2.0 everywhere, nothing useful to a project reserved for a paid offering.

## How it fits together

```
 baseveo-js / Studio / your app
              │  apikey + user token
              ▼
      ┌───────────────┐
      │    gateway    │  routing, API keys, token checks, rate limiting, CORS
      └───────┬───────┘
   /auth/v1   /rest/v1   /realtime/v1   /storage/v1   /meta/v1
      ▼          ▼            ▼              ▼            ▼
    auth       rest       realtime        storage       meta
      └──────────┴────────────┴──────────────┴────────────┘
                              ▼
                          Postgres
```

The gateway is the only public entry point. It verifies the API key and the user's token, then tells each service who the caller is. Services never call each other: they coordinate through Postgres.

## Repositories

### Services

| Repo | What it does |
| --- | --- |
| [baseveo-gateway](https://github.com/Baseveo/baseveo-gateway) | Single HTTP entry point: routing, API key and token verification, rate limiting, CORS |
| [baseveo-auth](https://github.com/Baseveo/baseveo-auth) | Sign-up and sign-in, OAuth, magic links, MFA, sessions, token issuance |
| [baseveo-rest](https://github.com/Baseveo/baseveo-rest) | REST API generated from the Postgres schema, enforcing RLS |
| [baseveo-realtime](https://github.com/Baseveo/baseveo-realtime) | Postgres changes, broadcast and presence over WebSocket |
| [baseveo-storage](https://github.com/Baseveo/baseveo-storage) | File storage with access controlled by Postgres policies |
| [baseveo-meta](https://github.com/Baseveo/baseveo-meta) | Database catalog and SQL execution for Studio |
| [baseveo-functions](https://github.com/Baseveo/baseveo-functions) | Edge functions: the project's own TypeScript, each function in a sandbox |

### Tools and SDKs

| Repo | What it does |
| --- | --- |
| [baseveo-js](https://github.com/Baseveo/baseveo-js) | TypeScript client SDK (`@baseveo/baseveo-js`, not yet published on npm) |
| [baseveo-cli](https://github.com/Baseveo/baseveo-cli) | Developer CLI: init a project, run it locally, migrations, generated types |
| [baseveo-studio](https://github.com/Baseveo/baseveo-studio) | Web dashboard: tables, SQL editor, users, files |

### Foundations

| Repo | What it does |
| --- | --- |
| [baseveo-go](https://github.com/Baseveo/baseveo-go) | Go library shared by the services |
| [baseveo-infra](https://github.com/Baseveo/baseveo-infra) | Self-hosting with Docker Compose |

## Getting started

With Docker and the [Baseveo CLI](https://github.com/Baseveo/baseveo-cli) installed:

```bash
cd my-app
baseveo init    # creates baseveo/ with config, secrets and migrations
baseveo start   # runs the whole stack locally and prints its URL and keys
```

Then connect from your app with the SDK, built from [baseveo-js](https://github.com/Baseveo/baseveo-js) until it is published on npm:

```ts
import { createClient } from '@baseveo/baseveo-js';

const baseveo = createClient({ url: 'http://localhost:54400', apiKey: '<anon key>' });
const { data, error } = await baseveo.from('todos').select();
```

To self-host, see [baseveo-infra](https://github.com/Baseveo/baseveo-infra).

## Contributing

Every repo is licensed under [Apache-2.0](https://github.com/Baseveo/.github/blob/main/LICENSE). Contributions are welcome and signed off with `git commit -s` (DCO): see the [contribution guide](https://github.com/Baseveo/.github/blob/main/CONTRIBUTING.md). To report a vulnerability, follow the [security policy](https://github.com/Baseveo/.github/blob/main/SECURITY.md).
