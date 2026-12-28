# When something breaks

Laptops fall asleep, programs are killed, and answers get lost on their way. The platform expects that. It never repeats a change blindly, because the first one may have worked.

![The order goes out and the house is built, but the answer never arrives, because the program was killed. A new one reads the journal, looks at the building site, finds the house and builds nothing twice](images/plan-recovery.jpg)

## The three rules

1. **Write it down first.** Before something changes outside, the order is on record, with a number of its own.
2. **Look before you repeat.** After a crash, the program reads what was written down and what really exists. Only then does it go on.
3. **Unclear means stop.** If it cannot tell what happened, it changes nothing more, says why, and waits for a person.

## What was tried on AWS

| What happened | What came of it |
| --- | --- |
| A worker was stopped after a release was saved, but before anybody knew | Its replacement finished the same request after 15.8 seconds. Nothing was done twice |
| The program was killed while it deleted an app | Started again, it went on at the same place |
| A build was cancelled in the middle of a release | The release was closed with a reason. The running version stayed |
| A new version failed only inside the cluster | The last good one was back after 34 seconds, and every request was answered |

## What the portal shows

| Status | Who does something next |
| --- | --- |
| Accepted | The program, when it is its turn. [Why it waits](SERVICE_REQUESTS.md#why-something-waits) stands below the name |
| Awaiting operator | Somebody who runs the platform |
| Build failed | You, with a new commit |
| Running, Starting, Building, Going back | Nobody. The platform is at work |
| Taken back | You. The version before it is online, and the reason stands next to it |
| Needs reconciliation | Somebody who runs the platform |

## Continue by hand

Read the reason first. It is in `failure.log` in the private folder `.local/cloud/services/<id>`. Then:

```sh
.venv/bin/python scripts/service_requests.py list
.venv/bin/python scripts/service_requests.py release NAME
```

The same works with `create` and `delete`. Every step looks first at what is already there. If a second run could make something twice, the command refuses and names the folder with the records.

For a machine, a database, a bucket or a queue, use `plan` and `apply` of [the template command](SERVICE_TEMPLATES.md#which-ones-start-by-themselves). The new plan contains only what is missing.

Never remove the lock of a Terraform state because it is in the way. It may belong to a run that still works.
