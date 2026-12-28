# Who may do what

Six identities, and each of them opens one door. No cloud key is stored anywhere: whoever needs something from AWS proves who they are and gets a right that ends by itself.

![A long building with six rooms and six doors, and in front of each door somebody with one key. There is no door between the rooms](images/plan-identities.jpg)

| Who | Shows | May |
| --- | --- | --- |
| A person, in the portal or on the command line | A sign-in through Keycloak | Read or write what belongs to their team. The catalog decides, not the token |
| A [coding agent](CODING_AGENTS.md) | A sign-in of its own, for one address | Read what its person sees, and propose |
| The Terraform job in the cluster | EKS Pod Identity | Change the state and the resources of one service |
| The build on GitHub | A signed statement about its run | Push images into the repository of one service, from `main` only |
| The build of your own app | Nothing. It has no identity at all | Build and try out code, without a way to the cloud |
| Whoever writes the branch | An account for Git | Add one commit on top of the one that it has read |
| Argo CD | A key that only reads | Start what the branch says, in one part of the cluster |
| The check | A right to read | Look at the cluster and ask the public address |
| Whoever runs the platform | A short AWS login, no access key | Everything. Give this person a second factor |

## Teams

A service belongs to a team. In a team, a **reader** sees everything and changes nothing, and a **writer** may ask for changes. Nobody sees that another team exists.

## What the platform never does

- **Store a cloud key**, on GitHub, in the catalog or in a file.
- **Let the worker check itself.** The result comes from another program with other rights.
- **Take a name for a proof.** Resources, images and plans are compared by their ID or checksum.
- **Send something home.** Nothing in the code reports to anybody.

## Before the internet reaches it

The sign-in server runs in its development mode, and services answer over plain HTTP. Keep the API, the portal and the sign-in on your own machine until [that has changed](STATUS.md#before-a-whole-company-depends-on-it). Please report security problems [privately](../SECURITY.md).
