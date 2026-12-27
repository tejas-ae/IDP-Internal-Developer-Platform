# Let a coding agent use the platform

**An agent may ask for everything and decide nothing.**

A coding agent writes an app in your editor. To put it online, it would usually need your rights: a cloud key, or a program that is signed in as you. Then it can do whatever you can do, also by mistake, and also because a text in some repository told it to.

Here an agent gets a door of its own. It sees what you see and proposes changes. You read exactly what it wants, what it costs, and say yes or no in the portal. Then the platform does the work as for every other request, and the agent learns the result only after it was checked.

![The way of a proposal, drawn as a house: the agent sits outside and has one door, to a counter. Its proposal lies on your desk now, and you read it. The door to the workshop is closed, and the new service in the AWS account is only planned](images/agents-house.jpg)

On the [home page](PORTAL_DESIGN.md#the-home-page) this drawing moves, and it shows where each thing ends that an agent cannot do.

```mermaid
sequenceDiagram
    participant A as Coding agent
    participant P as Platform
    participant Y as You, in the portal
    A->>P: Which kinds are there, and what do they cost?
    A->>P: Propose: new app from this repository, with a database
    P-->>A: Nothing has started. Give your person this link
    Y->>P: Read it and say yes to exactly this
    P->>P: Build, test, create, check
    A->>P: How far is it?
    P-->>A: Done, proven: a separate check asked the public address
```

## What it can do

It speaks the [Model Context Protocol](https://modelcontextprotocol.io), so any program that knows this protocol can use it.

| Tool | What it does |
| --- | --- |
| `list_kinds`, `prepare_app` | The kinds of services with their settings and prices, and whether they [start by themselves](SERVICE_REQUESTS.md#why-something-waits) after the yes. The [rules for an app](OWN_APPS.md#what-an-app-has-to-do), and whether its repository can be read |
| `list_services`, `follow_service` | Services, their health, addresses and costs. How far the last request is, and why it failed |
| `propose_service`, `propose_release`, `propose_database` | Ask for a new service, a new or an earlier version, or a database for an app |
| `follow_proposal`, `withdraw_proposal` | Wait for the answer of the person, or take the question back |

There is no tool that confirms a proposal and none that deletes a service. If an app [releases every push](OWN_APPS.md#release-every-push), the agent needs no proposal for a new version. It pushes, and if the version is not healthy, it reads the reason and corrects its code.

## Set it up

Once for each installation. A new one knows the sign-in for agents already. One that is in use learns it with this command. The sign-in server restarts once, is backed up before, and keeps everything it has:

```sh
uv run --locked python scripts/identity_local.py add-agents
```

Then open the door. Without this line in `.env`, the address does not exist:

```sh
OIDC_AGENT_CLIENT_ID=platform-agent
```

Start the API again. If agents connect at another address than `http://127.0.0.1:58001/mcp`, name it in `AGENT_URL` first. It has to be HTTPS as soon as it is not on the same machine.

## Connect an agent

In the portal, open your account. It shows both values. Every program has its own place for them:

| | |
| --- | --- |
| Transport | Streamable HTTP |
| Address | `http://127.0.0.1:58001/mcp` |
| Client ID | `platform-agent` |
| Client secret | None |

The first use opens your browser. You sign in as usual, read what the agent may do and say yes. If it asks only for `platform:read`, it can look and not even propose.

Now say what you want: *"Put this repository online with a database."* Programs that support prompts also offer **Put this repository online**.

## What holds if something goes wrong

| What happens | Why it is no disaster |
| --- | --- |
| A text in a repository misleads the agent | It can only propose. The dialog shows what would be done in the words of the platform, line by line, and the sentence of the agent apart from it |
| The agent wants to confirm its own proposal | Only the portal can say yes. The command line cannot, because an agent can often use the one of its person |
| The proposal changes after you have read it | It cannot. Your yes carries the checksum of what you saw, and the catalog compares it |
| Somebody pushes other code after you have read it | A release names one commit, and the dialog leads to its code. If the branch has moved on when the work starts, nothing goes online |
| It claims that everything is online | `proven` is true only when a [separate check](OWN_APPS.md#what-keeps-this-safe) has said so |
| Its token gets lost | It lives for five minutes and opens this one address. Every other part of the API refuses it |
| It asks again and again | 90 calls a minute, three that wait at the same time, five open proposals, and each one ends after a day |
| A website in your browser tries the address | Calls from other pages and under other names are refused |
| You want to stop it | One switch in your account. Every agent of yours stops at once, also one that is waiting, and its open proposals are taken back |

An agent has the rights of its person and never more. If you may only read, it cannot propose anything. What came out of a proposal says so in its history: *Proposed by*, and the request is in the name of whoever confirmed it.

## What it does not protect from

- **An agent that controls your browser is you.** If it can click in your signed-in portal, it can click *Yes*.
- **A new app is a yes to its branch.** The newest commit is built when the work starts, and if it fails its test run, the next one is tried. Only a later release is about one commit.
- **The name of an agent is its own claim.** It is shown as such, and nothing depends on it.
- **An agent stays signed in** for a week without use and for a month at most. The switch works at once in any case.
- **Programs that want to register themselves** at the sign-in server cannot. They need the client ID from above.

## How it is built

The door is part of the API, with [nine tools and their rules in one file](../src/platform_api/agents.py). It has no rights of its own: every answer is what the catalog gives this person, and a request goes through [the same checks](../src/platform_api/requests.py) as one from the portal. A [proposal in the catalog](../migrations/versions/catalog_proposals.py) can only be confirmed, declined or withdrawn, and its request is saved in the same moment as the yes.

[Tests with the official client](../tests/test_agents.py), in the newest version of the protocol and in the one before · [Tests of the decision](../tests/test_proposals.py) · [The sign-in](../deploy/local/platform-agent.json)
