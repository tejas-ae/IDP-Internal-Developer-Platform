# Coding agents

**An agent may ask for everything and decide nothing.** It proposes a service, a release or a database. You read exactly what would happen, and only your yes in the portal starts it.

![The way of a proposal, drawn as a house: the agent sits outside and has one door, to a counter. Its proposal lies on your desk now, and you read it. The door to the workshop is closed, and the new service in the AWS account is only planned](images/plan-agents.jpg)

## Connect one

The door speaks the [Model Context Protocol](https://modelcontextprotocol.io), so any program that knows it can use it. Your account in the portal shows both values:

| | |
| --- | --- |
| Transport | Streamable HTTP |
| Address | `http://127.0.0.1:58001/mcp` |
| Client ID | `platform-agent` |
| Client secret | None |

The first use opens your browser. You sign in, read what the agent may do and say yes. Then say what you want: *"Put this repository online with a database."*

## What it can use

| Tool | What it does |
| --- | --- |
| `list_kinds`, `prepare_app` | The kinds with their prices, and whether they start by themselves. The rules for an app |
| `list_services`, `follow_service` | Services, their health and costs. How far a request is, and why it failed or waits |
| `propose_service`, `propose_release`, `propose_database` | Ask for a new service, a version, or a database for an app |
| `follow_proposal`, `withdraw_proposal` | Wait for your answer, or take the question back |

No tool confirms anything, and none deletes a service.

## What holds if something goes wrong

| What happens | Why it is no disaster |
| --- | --- |
| A text in a repository misleads it | It can only propose. The dialog says in the words of the platform what would be done, and the sentence of the agent stands apart |
| It wants to confirm its own proposal | Only the portal can. The command line cannot either, because an agent may use it |
| The proposal or the code changes after you have read it | Your yes carries the checksum of what you saw, and a release names one commit |
| It says that everything is online | `proven` is true only after a separate check |
| Its token gets lost | It lives for five minutes and opens this one address |
| It asks again and again | 90 calls a minute, five open proposals, and each one ends after a day |
| You want to stop it | One switch in your account stops every agent of yours at once |

An agent has the rights of its person and never more. Its requests are in the name of whoever confirmed them.

## Open the door

Once for each installation. A new one knows the sign-in for agents already. One that is in use learns it with the first command, which restarts the sign-in server once and backs it up before. Then add the line to `.env` and start the API again:

```sh
uv run --locked python scripts/identity_local.py add-agents
echo 'OIDC_AGENT_CLIENT_ID=platform-agent' >> .env
```

Without this line, the address does not exist. If agents connect from another machine, name the address in `AGENT_URL`. It has to be HTTPS then.

## What it does not protect from

- **An agent that controls your browser is you.** If it can click in your signed-in portal, it can click *Yes*.
- **A new app is a yes to its branch.** The newest commit is built when the work starts. Only a later release is about one commit.
- **Its name is its own claim**, and shown as one.
- **Programs that want to register themselves** at the sign-in server cannot. They need the client ID.
