# Portal and site

Everything that somebody sees in a browser: the home page, the [documentation](../docs/README.md), the demo, and the portal behind the sign-in. React and TypeScript, without a server of its own.

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run dev
```

| Address | What opens | Where it is |
| --- | --- | --- |
| `/` | The home page | `src/home` |
| `/docs/` | The documentation, made from the files in [`docs`](../docs) | `src/docs` |
| `/demo/` | The portal with a small platform in the browser | `src/demo` |
| `/login/` | The sign-in | `src/login` |
| `/app/` | The portal of a signed-in team | `src` |

The drawings that move are in `src/plan`, one file for each. `/qa/plans.html` shows all of them while the development server runs.

[Connect it to a real catalog](../docs/DEVELOPMENT.md#the-portal-with-a-real-catalog) · [Put the site online](../docs/OPERATIONS.md#put-the-site-online)

## What it relies on

- **It has no rights of its own.** It asks the API with the token of the person, and the API decides.
- **The token stays in the memory of the page.** After a reload, somebody signs in again. No `VITE_` value may be a secret, because all of them are in the files of the site.
- **It never repeats a request blindly.** Before a request leaves, it is saved with a key of its own. If the answer gets lost, the same key is sent again, and the catalog accepts it once.
- **It invents nothing.** What nobody has recorded is shown as unknown, also when a later step is done.

## Tests

```sh
npm test
npm run build
npm run format:check
```

They compare every number on the home page with the report that it comes from, follow every link of the documentation, measure every drawing, and play the demo in random order.
