# Databases

An app gets a database with one choice in the portal, 52 seconds later in the recorded run. Nobody sees or copies a password. Several apps can share one server, and none of them can look into the others.

![A PostgreSQL server as a building with three rooms. Two apps stand in front of it, each with a way to a room of its own. The key of the first one lies in a small safe next to it](images/plan-databases.jpg)

## Connect an app

You need a [PostgreSQL database](SERVICE_TEMPLATES.md) in your team. Then, on the page of the app, choose **Use one** next to **Database**. The form for a new app offers it too. On the command line:

```sh
uv run --locked idp use-database APP_ID --database DATABASE_ID --expected-generation 3
```

The running version is started once more, without a build. Now it finds:

| Variable | Content |
| --- | --- |
| `DATABASE_URL` | `postgresql://user:password@address:5432/name?sslmode=verify-full&sslrootcert=/etc/platform/database-ca.pem` |
| `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`, `PGSSLMODE`, `PGSSLROOTCERT` | The same in parts |

`verify-full` means that the app checks who answers before it sends its password.

## What to know as a developer

- **Your app makes its own tables.** It owns its database and can do everything in it.
- **Every push is tried out with a database too**, an empty one on GitHub.
- **Two versions run side by side for a few seconds.** If a new one changes tables, both have to get along with them.
- **`--none` ends the use.** The user is locked and the data stays. Connect the app again, and it finds everything.

## What keeps this safe

| Risk | What prevents it |
| --- | --- |
| Somebody reads the password | It is in one Secret in the cluster, for this app only. Git, the catalog, the portal, GitHub and the logs never have it |
| An app reads the data of another one | Its user may enter only its own database |
| An app takes all connections | At most 20 for each |
| Somebody deletes a database that is used | Refused, and the answer names the apps |
| The database needs a public address for its setup | It has none. A small Pod in the cluster passes the encrypted bytes on for about a minute |
| The new version does not get along with it | The version without the database comes back, and the user is locked |

## Limits

- A backup holds the whole server. The data of one app cannot be restored alone.
- The password changes only when you disconnect the app and connect it again.
- A virtual machine has the way to the server, but you enter address and password yourself.
- Deleting the server leaves one last snapshot, for a few cents a month, until you delete it in AWS.
